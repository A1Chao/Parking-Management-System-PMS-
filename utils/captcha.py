from io import BytesIO
import random
import string

from PIL import Image, ImageDraw, ImageFilter, ImageFont

# 去除易混淆字符 0/O/o, 1/I/l
CAPTCHA_CHARS = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _load_font(size: int):
    font_candidates = [
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/consolab.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in font_candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def generate_captcha(length: int = 4, width: int = 128, height: int = 42) -> tuple[str, bytes]:
    """生成图片验证码，返回 (验证码文本, PNG 字节流)"""
    code = "".join(random.choices(CAPTCHA_CHARS, k=length))
    bg_color = (
        random.randint(238, 250),
        random.randint(242, 252),
        random.randint(246, 255),
    )
    image = Image.new("RGB", (width, height), bg_color)
    draw = ImageDraw.Draw(image)
    font = _load_font(28)

    # 干扰线
    for _ in range(5):
        x1, y1 = random.randint(0, width), random.randint(0, height)
        x2, y2 = random.randint(0, width), random.randint(0, height)
        line_color = (
            random.randint(150, 210),
            random.randint(160, 215),
            random.randint(170, 220),
        )
        draw.line([(x1, y1), (x2, y2)], fill=line_color, width=1)

    # 干扰点
    for _ in range(90):
        px, py = random.randint(0, width - 1), random.randint(0, height - 1)
        dot_color = (
            random.randint(120, 200),
            random.randint(120, 200),
            random.randint(120, 200),
        )
        draw.point((px, py), fill=dot_color)

    # 绘制字符
    step = width // (length + 1)
    for idx, ch in enumerate(code):
        char_color = (
            random.randint(20, 95),
            random.randint(35, 110),
            random.randint(70, 155),
        )
        x = step * idx + random.randint(10, 18)
        y = random.randint(4, 10)
        draw.text((x, y), ch, font=font, fill=char_color)

    image = image.filter(ImageFilter.SMOOTH)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return code, buffer.getvalue()
