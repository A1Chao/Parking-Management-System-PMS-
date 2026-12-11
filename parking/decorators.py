from functools import wraps
import logging

from django.contrib import messages
from django.shortcuts import redirect

from utils.response import ajax_err
from .context_processors import is_admin_user

logger = logging.getLogger(__name__)


def admin_required(view_func):
    """仅管理员可访问（普通页面跳转看板，Ajax 返回 HTTP 200 status=False）"""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not is_admin_user(request.user):
            is_ajax = (
                request.headers.get("X-Requested-With") == "XMLHttpRequest"
                or request.path_info.startswith("/api/")
                or request.method == "POST"
            )
            if is_ajax:
                return ajax_err("权限不足：仅管理员可执行该操作")
            messages.warning(request, "权限不足：该模块仅限管理员访问")
            return redirect("parking:dashboard")
        return view_func(request, *args, **kwargs)

    return _wrapped


def ajax_view(view_func):
    """保证所有 Ajax 接口异常均返回 HTTP 200 + status=False，不向前端抛出 500"""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        try:
            return view_func(request, *args, **kwargs)
        except Exception as exc:
            logger.exception("Ajax view error in %s: %s", view_func.__name__, exc)
            return ajax_err(f"操作失败：{exc}")

    return _wrapped
