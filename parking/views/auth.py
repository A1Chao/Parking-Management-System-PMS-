from django.contrib.auth import authenticate, login, logout
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from parking.decorators import ajax_view
from parking.services import log_operation
from utils.captcha import generate_captcha
from utils.response import ajax_err, ajax_ok


def captcha_view(request):
    """生成并输出图片验证码，同时将答案写入 Session"""
    code, image_bytes = generate_captcha()
    request.session["login_captcha"] = code.upper()
    response = HttpResponse(image_bytes, content_type="image/png")
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@require_http_methods(["GET", "POST"])
def login_view(request):
    """用户名 + 密码 + 图片验证码登录（支持 Ajax 返回字段级错误与普通表单提交）"""
    if request.user.is_authenticated and request.method == "GET":
        return redirect("parking:dashboard")

    if request.method == "GET":
        next_url = request.GET.get("next", "/")
        return render(request, "parking/login.html", {"next": next_url})

    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    username = (request.POST.get("username") or "").strip()
    password = request.POST.get("password") or ""
    captcha_input = (request.POST.get("captcha") or "").strip().upper()
    next_url = request.POST.get("next") or "/"

    errors: dict[str, list[str]] = {}
    if not username:
        errors["username"] = ["请输入用户名"]
    if not password:
        errors["password"] = ["请输入密码"]
    if not captcha_input:
        errors["captcha"] = ["请输入图形验证码"]

    saved_captcha = (request.session.get("login_captcha") or "").upper()
    # 验证后立即失效，防止验证码重放
    request.session.pop("login_captcha", None)

    if not errors and (not saved_captcha or captcha_input != saved_captcha):
        errors["captcha"] = ["验证码错误或已过期，请点击图片刷新"]

    if errors:
        if is_ajax:
            return ajax_err("请检查输入信息", errors=errors)
        return render(
            request,
            "parking/login.html",
            {"errors": errors, "username": username, "next": next_url},
        )

    user = authenticate(request, username=username, password=password)
    if user is None:
        err_msg = "用户名或密码错误"
        if is_ajax:
            return ajax_err(err_msg, errors={"password": [err_msg]})
        return render(
            request,
            "parking/login.html",
            {"errors": {"password": [err_msg]}, "username": username, "next": next_url},
        )

    if not user.is_active:
        err_msg = "该账号已被禁用，请联系管理员"
        if is_ajax:
            return ajax_err(err_msg, errors={"username": [err_msg]})
        return render(
            request,
            "parking/login.html",
            {"errors": {"username": [err_msg]}, "username": username, "next": next_url},
        )

    login(request, user)
    log_operation(
        request,
        action="login",
        target_type="用户会话",
        target_id=str(user.id),
        detail=f"用户 {user.username} 登录系统",
        operator=user,
    )

    # 仅允许站内相对跳转，防止开放重定向
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = "/"

    if is_ajax:
        return ajax_ok({"redirect": next_url}, message="登录成功")
    return redirect(next_url)


@require_http_methods(["GET", "POST"])
def logout_view(request):
    """注销登录并清空 Session"""
    if request.user.is_authenticated:
        log_operation(
            request,
            action="logout",
            target_type="用户会话",
            target_id=str(request.user.id),
            detail=f"用户 {request.user.username} 注销登录",
        )
    logout(request)
    return redirect("parking:login")
