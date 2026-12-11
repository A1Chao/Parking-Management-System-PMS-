/**
 * 智慧停车管理系统前端公共脚本
 * - CSRF 处理 & 统一 Ajax 封装
 * - 字段级表单错误渲染
 * - Toast 提示与二次确认弹窗
 * - 选做7：中国车牌号前端实时校验
 */
window.SP = (function () {
  const CN_PLATE_REGEX =
    /^[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领][A-HJ-NP-Z](?:[A-HJ-NP-Z0-9]{4}[A-HJ-NP-Z0-9挂学警港澳]|[DF][A-HJ-NP-Z0-9][0-9]{4}|[0-9]{5}[DF])$/;

  function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return decodeURIComponent(parts.pop().split(";").shift());
    return "";
  }

  function normalizePlate(raw) {
    return (raw || "").replace(/[\s·•.\-_/]/g, "").toUpperCase();
  }

  function validatePlate(raw) {
    const plate = normalizePlate(raw);
    return CN_PLATE_REGEX.test(plate);
  }

  /**
   * 选做7：绑定车牌号输入框实时校验，输入时即时提示普通蓝牌/新能源绿牌或格式错误
   */
  function attachPlateValidator(inputEl, hintEl) {
    if (!inputEl) return;
    let hint = hintEl;
    if (!hint) {
      hint = inputEl.parentElement.querySelector(".plate-live-hint");
      if (!hint) {
        hint = document.createElement("div");
        hint.className = "plate-live-hint";
        inputEl.insertAdjacentElement("afterend", hint);
      }
    }

    const runCheck = () => {
      const normalized = normalizePlate(inputEl.value);
      if (inputEl.value !== normalized) {
        const pos = inputEl.selectionStart;
        inputEl.value = normalized;
        if (pos !== null) {
          try {
            inputEl.setSelectionRange(pos, pos);
          } catch (_) {}
        }
      }
      if (!normalized) {
        inputEl.classList.remove("is-valid", "is-invalid");
        hint.textContent = "支持 7 位普通车牌（如 京A88888）及 8 位新能源车牌（如 粤BD12345）";
        hint.className = "plate-live-hint text-muted";
        return;
      }
      if (validatePlate(normalized)) {
        inputEl.classList.remove("is-invalid");
        inputEl.classList.add("is-valid");
        const tag = normalized.length === 8 ? "合法 8 位新能源车牌" : "合法 7 位标准车牌";
        hint.innerHTML = `<span class="text-success fw-semibold">✓ ${tag}：${escapeHtml(normalized)}</span>`;
      } else {
        inputEl.classList.remove("is-valid");
        inputEl.classList.add("is-invalid");
        hint.innerHTML = `<span class="text-danger">✕ 车牌格式不规范（当前 ${normalized.length} 位），示例：京A88888 / 粤BD12345</span>`;
      }
    };

    inputEl.addEventListener("input", runCheck);
    inputEl.addEventListener("blur", runCheck);
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, type = "success") {
    const container = document.getElementById("sp-toast-container");
    if (!container) {
      alert(message);
      return;
    }
    const bgMap = {
      success: "text-bg-success",
      danger: "text-bg-danger",
      warning: "text-bg-warning",
      info: "text-bg-primary",
    };
    const cls = bgMap[type] || "text-bg-dark";
    const el = document.createElement("div");
    el.className = `toast align-items-center ${cls} border-0`;
    el.setAttribute("role", "alert");
    el.innerHTML = `
      <div class="d-flex">
        <div class="toast-body">${escapeHtml(message)}</div>
        <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
      </div>`;
    container.appendChild(el);
    if (window.bootstrap && window.bootstrap.Toast) {
      const t = new window.bootstrap.Toast(el, { delay: 3500 });
      t.show();
      el.addEventListener("hidden.bs.toast", () => el.remove());
    } else {
      el.classList.add("show");
      setTimeout(() => el.remove(), 3500);
    }
  }

  function clearFormErrors(form) {
    if (!form) return;
    form.querySelectorAll(".is-invalid").forEach((el) => el.classList.remove("is-invalid"));
    form.querySelectorAll(".sp-field-error").forEach((el) => {
      el.textContent = "";
      el.style.display = "none";
    });
    const nonField = form.querySelector(".sp-form-alert");
    if (nonField) {
      nonField.classList.add("d-none");
      nonField.textContent = "";
    }
  }

  function renderFormErrors(form, errors, fallbackError) {
    if (!form) return;
    clearFormErrors(form);
    let rendered = false;
    if (errors && typeof errors === "object") {
      Object.entries(errors).forEach(([field, msgs]) => {
        const text = Array.isArray(msgs) ? msgs.join("；") : String(msgs);
        const input = form.querySelector(`[name="${field}"]`);
        if (input) {
          input.classList.add("is-invalid");
          let fb = form.querySelector(`.sp-field-error[data-field="${field}"]`);
          if (!fb) {
            fb = document.createElement("div");
            fb.className = "invalid-feedback sp-field-error";
            fb.dataset.field = field;
            input.insertAdjacentElement("afterend", fb);
          }
          fb.textContent = text;
          fb.style.display = "block";
          rendered = true;
        }
      });
    }
    const nonField = form.querySelector(".sp-form-alert");
    if (nonField && (fallbackError || !rendered)) {
      nonField.textContent = fallbackError || "提交失败，请检查表单输入";
      nonField.classList.remove("d-none");
    }
  }

  async function ajaxPost(url, payload) {
    let body;
    const headers = {
      "X-Requested-With": "XMLHttpRequest",
      "X-CSRFToken": getCookie("csrftoken"),
    };
    if (payload instanceof FormData) {
      body = payload;
    } else {
      body = new URLSearchParams();
      Object.entries(payload || {}).forEach(([k, v]) => {
        if (Array.isArray(v)) {
          v.forEach((item) => body.append(k, item));
        } else if (v !== undefined && v !== null) {
          body.append(k, String(v));
        }
      });
    }

    const res = await fetch(url, {
      method: "POST",
      headers,
      body,
      credentials: "same-origin",
    });
    const json = await res.json();
    if (!json.status && json.data && json.data.redirect) {
      window.location.href = json.data.redirect;
    }
    return json;
  }

  async function ajaxGet(url) {
    const res = await fetch(url, {
      method: "GET",
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    });
    const json = await res.json();
    if (!json.status && json.data && json.data.redirect) {
      window.location.href = json.data.redirect;
    }
    return json;
  }

  async function refreshPartial(containerSelector, url) {
    const target = document.querySelector(containerSelector);
    if (!target) return;
    const sep = url.includes("?") ? "&" : "?";
    const res = await fetch(`${url}${sep}partial=1`, {
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    });
    const html = await res.text();
    target.innerHTML = html;
  }

  let _confirmCallback = null;
  function confirmAction(title, message, onConfirm) {
    const modalEl = document.getElementById("spConfirmModal");
    if (!modalEl || !window.bootstrap) {
      if (window.confirm(message)) onConfirm();
      return;
    }
    document.getElementById("spConfirmTitle").textContent = title || "确认操作";
    document.getElementById("spConfirmBody").textContent = message || "确定要继续此操作吗？";
    _confirmCallback = onConfirm;
    const modal = window.bootstrap.Modal.getOrCreateInstance(modalEl);
    modal.show();
  }

  function previewImage(url, title) {
    const modalEl = document.getElementById("spImageModal");
    if (!modalEl || !url) return;
    document.getElementById("spImageModalTitle").textContent = title || "抓拍图片预览";
    document.getElementById("spImageModalImg").src = url;
    window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
  }

  document.addEventListener("DOMContentLoaded", () => {
    // 绑定通用确认弹窗按钮
    const confirmBtn = document.getElementById("spConfirmOkBtn");
    if (confirmBtn) {
      confirmBtn.addEventListener("click", () => {
        const modalEl = document.getElementById("spConfirmModal");
        window.bootstrap.Modal.getOrCreateInstance(modalEl).hide();
        if (typeof _confirmCallback === "function") {
          const fn = _confirmCallback;
          _confirmCallback = null;
          fn();
        }
      });
    }
    // 自动给带 data-plate-validate 属性的输入框挂载实时校验
    document.querySelectorAll("[data-plate-validate]").forEach((el) => {
      attachPlateValidator(el);
    });
  });

  return {
    getCookie,
    normalizePlate,
    validatePlate,
    attachPlateValidator,
    escapeHtml,
    showToast,
    clearFormErrors,
    renderFormErrors,
    ajaxPost,
    ajaxGet,
    refreshPartial,
    confirmAction,
    previewImage,
  };
})();
