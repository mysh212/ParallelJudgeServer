import logging

from .models import UserActivityLog

logger = logging.getLogger(__name__)


def log_user_activity(request=None, action="", target="", detail=None, user=None):
    try:
        u = user
        if u is None and request is not None:
            u = getattr(request, "user", None)
        if u is not None and not getattr(u, "is_authenticated", False):
            u = None
        UserActivityLog.objects.create(
            user=u,
            username=getattr(u, "username", "") or "",
            action=action or "",
            ip=getattr(request, "ip", "") if request else "",
            user_agent=(request.META.get("HTTP_USER_AGENT", "") or "")[:500] if request else "",
            path=(getattr(request, "path", "") or "")[:500] if request else "",
            method=(getattr(request, "method", "") or "")[:10] if request else "",
            target=str(target)[:500] if target is not None else "",
            detail=detail or {},
        )
    except Exception:
        logger.exception("Failed to record user activity: %s", action)
