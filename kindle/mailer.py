# -*- coding: utf-8 -*-
"""Send-to-Kindle 邮件投递（SMTP）。

设计要点：
  - **完全复用现有 MIME 构造**：正文/附件逻辑直接调 `kindle.epub.make_eml`，
    本模块只负责「把字节发出去」，不重复造邮件内容。
  - **凭据不落库、不进日志**：主机/端口/账号/密码全部由调用方（前端表单 /
    环境变量）传入；日志里只记录主机与收件人，绝不打印密码。
  - **标准库实现**：只用 smtplib + ssl，无新增依赖；支持 STARTTLS（587）与
    隐式 TLS（465）两种常见发信方式。
  - **亚马逊限制由用户负责**：收件人须是 <设备名>@kindle.com，发件邮箱须在
    「已批准的个人文档电子邮件列表」里——这些在 UI 提示，代码不假设。

典型用法（Gmail / QQ 邮箱的 SMTP）：
    send(
        epub_path="/path/to/book.epub",
        to_addr="name@kindle.com",
        from_addr="you@gmail.com",
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        username="you@gmail.com",
        password="<应用专用密码>",
        use_tls=True,
    )
"""
from __future__ import annotations

import smtplib
import ssl
from email.utils import parseaddr

from .epub import make_eml


class MailError(Exception):
    """可安全回传给前端的邮件发送错误（不含凭据）。"""


def validate(to_addr: str, from_addr: str) -> None:
    """发送前做最基本的地址校验，避免把明显的错误丢给 SMTP 服务器。"""
    for label, addr in (("收件人", to_addr), ("发件人", from_addr)):
        name, parsed = parseaddr(addr)
        if not parsed or "@" not in parsed:
            raise MailError(f"{label}邮箱地址无效：{addr!r}")


def send(
    epub_path: str,
    to_addr: str,
    from_addr: str,
    smtp_host: str,
    smtp_port: int = 587,
    username: str = "",
    password: str = "",
    use_tls: bool = True,
    subject: str = "",
    body: str = "",
    timeout: int = 60,
) -> dict:
    """把 EPUB 作为附件通过 SMTP 发给 Kindle 邮箱。

    返回 {"ok": True, "to": ..., "size": ...}；失败抛 MailError。
    """
    validate(to_addr, from_addr)
    if not smtp_host:
        raise MailError("SMTP 服务器地址不能为空")
    if not 1 <= int(smtp_port) <= 65535:
        raise MailError(f"SMTP 端口无效：{smtp_port}")

    blob = make_eml(epub_path, to_addr, from_addr, subject=subject, body=body)
    user = username or from_addr
    try:
        if int(smtp_port) == 465:
            # 隐式 TLS：连接即加密
            with smtplib.SMTP_SSL(smtp_host, int(smtp_port), timeout=timeout,
                                  context=ssl.create_default_context()) as s:
                if user:
                    s.login(user, password)
                s.sendmail(from_addr, [to_addr], blob)
        else:
            # STARTTLS：先明文连接再升级（Gmail / QQ / Outlook 常用 587）
            with smtplib.SMTP(smtp_host, int(smtp_port), timeout=timeout) as s:
                s.ehlo()
                if use_tls:
                    s.starttls(context=ssl.create_default_context())
                    s.ehlo()
                if user:
                    s.login(user, password)
                s.sendmail(from_addr, [to_addr], blob)
    except smtplib.SMTPAuthenticationError as ex:
        # 常见原因：用了登录密码而非应用专用密码 / 未加入已批准列表
        raise MailError(
            "SMTP 认证失败：请检查账号与密码（多数邮箱需用「应用专用密码」），"
            f"并确认发件邮箱已加入亚马逊已批准列表。原始信息：{ex}"
        ) from ex
    except Exception as ex:
        raise MailError(f"SMTP 发送失败：{ex}") from ex

    return {"ok": True, "to": to_addr, "size": len(blob)}
