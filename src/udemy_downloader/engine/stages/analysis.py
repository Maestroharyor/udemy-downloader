"""Analysis stage — fetch lecture detail, run DRM gate, decide stream_only or
advance to Manifest/Segmenting.

Plan M2.3 + correction #2 (workers go through services): all DB reads/writes
go through `ctx.course_service` and `ctx.download_service`. No repository
imports here.
"""

from __future__ import annotations

import logging

from udemy_downloader.dtos import DrmStatus, StreamKind
from udemy_downloader.dtos.events import DownloadFailedEvent, DownloadStartedEvent
from udemy_downloader.events.topics import DOWNLOAD_FAILED, DOWNLOAD_STARTED

log = logging.getLogger(__name__)


# M2.10.4: Widevine routes forward to Manifest (which fetches MPD, walks
# PSSH, consults keystore). SAMPLE-AES + NO_STREAM still hard-refused here.
# AES128_UNSUPPORTED kept as legacy compat; M2.10.5 removes the entry once
# manifest emits AES128_DECRYPTABLE instead.
_DRM_TO_ERROR_CODE = {
    DrmStatus.SAMPLE_AES: "sample_aes",
    DrmStatus.AES128_UNSUPPORTED: "drm_pipeline_not_wired",
    DrmStatus.NO_STREAM: "no_stream",
}


async def run_analysis(ctx, download_id: int) -> None:  # type: ignore[no-untyped-def]
    download = await ctx.download_service.get(download_id)
    if download is None:
        return

    lecture_ctx = await ctx.course_service.get_lecture_context(download.lecture_id)
    if lecture_ctx is None:
        await ctx.download_service.mark_failed(
            download_id, error_code="lecture_missing", error_message="lecture row gone"
        )
        return

    ctx.event_bus.publish(
        DOWNLOAD_STARTED,
        DownloadStartedEvent(download_id=download_id, lecture_id=lecture_ctx.lecture_id),
    )

    detail = await ctx.adapter.fetch_lecture_detail(
        ctx.session, lecture_ctx.provider_course_id, lecture_ctx.provider_lecture_id
    )

    stream_type = (
        "drm"
        if detail.drm_status in {DrmStatus.WIDEVINE, DrmStatus.SAMPLE_AES}
        else "hls"
        if detail.drm_status == DrmStatus.AES128_PENDING_MANIFEST
        else "progressive_mp4"
        if any(v.kind == StreamKind.PROGRESSIVE_MP4 for v in detail.variants)
        else "none"
    )
    await ctx.course_service.update_lecture_drm(
        lecture_ctx.lecture_id,
        stream_type=stream_type,
        drm_status=detail.drm_status.value,
    )

    if detail.drm_status in _DRM_TO_ERROR_CODE:
        error_code = _DRM_TO_ERROR_CODE[detail.drm_status]
        await ctx.download_service.mark_stream_only(
            download_id,
            error_code=error_code,
            error_message=f"refused: {error_code}",
        )
        ctx.event_bus.publish(
            DOWNLOAD_FAILED,
            DownloadFailedEvent(
                download_id=download_id,
                lecture_id=lecture_ctx.lecture_id,
                error_code=error_code,
                error_message=f"refused: {error_code}",
                retryable=False,
            ),
        )
        return

    if not detail.variants:
        await ctx.download_service.mark_failed(
            download_id, error_code="no_variants", error_message="no playable variants"
        )
        return

    variant = detail.variants[0]
    # Plan M2.10: encryption_type defaults to "clear" but Manifest stage may
    # rewrite to "widevine" or "aes128" after manifest inspection + keystore.
    initial_encryption = "widevine_probe" if variant.kind == StreamKind.DASH else "clear"
    await ctx.download_service.set_variant(
        download_id, quality=variant.quality_label, encryption_type=initial_encryption
    )

    if variant.kind == StreamKind.PROGRESSIVE_MP4:
        await ctx.download_service.transition(download_id, "skip_manifest")
    else:
        # HLS or DASH — both need a manifest fetch
        await ctx.download_service.transition(download_id, "needs_manifest")
