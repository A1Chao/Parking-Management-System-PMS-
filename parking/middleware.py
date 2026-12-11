from urllib.parse import urlencode

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect


class LoginRequiredWhitelistMiddleware:
    """
    未登录访问任何业务页面时强制跳转登录页；
    登录页、验证码接口与静态资源处于白名单内。
    Ajax 请求未登录时统一返回 HTTP 200 + status=False。
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.exempt_prefixes = getattr(
            settings,
            "LOGIN_EXEMPT_PREFIXES",
            ("/login/", "/captcha/", "/static/", "/media/", "/favicon.ico"),
        )

    def __call__(self, request):
        path = request.path_info
        if not request.user.is_authenticated:
            if not any(path.startswith(prefix) for prefix in self.exempt_prefixes):
                is_ajax = (
                    request.headers.get("X-Requested-With") == "XMLHttpRequest"
                    or path.startswith("/api/")
                )
                if is_ajax:
                    return JsonResponse(
                        {
                            "status": False,
                            "data": {"redirect": settings.LOGIN_URL},
                            "error": "登录已过期或未登录，请重新登录",
                        },
                        status=200,
                    )
                query = urlencode({"next": request.get_full_path()})
                return redirect(f"{settings.LOGIN_URL}?{query}")
        return self.get_response(request)
