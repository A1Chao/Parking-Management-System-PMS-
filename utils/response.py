from django.http import JsonResponse


def ajax_ok(data=None, message: str = "") -> JsonResponse:
    """统一成功返回格式：{"status": true, "data": ..., "error": null}"""
    payload = {
        "status": True,
        "data": data if data is not None else {},
        "error": None,
    }
    if message:
        payload["message"] = message
    return JsonResponse(payload, status=200)


def ajax_err(error: str, errors: dict | None = None, data=None) -> JsonResponse:
    """
    统一业务失败返回格式：HTTP 200 + status=false。
    表单校验失败时附带字段级错误 {"errors": {"字段": ["消息"]}}。
    """
    payload = {
        "status": False,
        "data": data,
        "error": error,
    }
    if errors:
        payload["errors"] = errors
    return JsonResponse(payload, status=200)


def form_errors_dict(form) -> dict[str, list[str]]:
    """将 Django Form / ModelForm 错误转为 {"字段": ["消息"]} 结构"""
    result: dict[str, list[str]] = {}
    for field, err_list in form.errors.items():
        result[field] = [str(e) for e in err_list]
    return result
