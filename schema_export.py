# -*- coding: utf-8 -*-
"""
schema_export.py
-----------------
MS SQL Server 또는 MySQL 카탈로그를 조회하여, 이름 패턴(포함/제외)이 일치하는
테이블/프로시저/뷰의 명세서를 지정 서식의 엑셀 파일로 생성한다.

실행 환경: Windows VDI
출력 파일명: {System 입력값 - 파일시스템 금지문자만 치환}_{현재연도}.xlsx

MS SQL Server: sys.extended_properties(MS_Description)를 직접 사용.
MySQL        : MySQL 자체에는 뷰/프로시저/파라미터 코멘트 기능이 없거나(뷰) 위험하므로
               (컬럼 코멘트 변경 시 전체 컬럼 재정의 필요) 별도 관리 테이블
               `Schema_Description`에 JSON으로 저장한다. JSON_MERGE_PATCH를 이용해
               해당 항목만 부분 갱신하므로, 이미 저장된 다른 항목은 절대 건드리지 않는다.

필요 패키지 (PyInstaller로 exe 빌드 시 함께 번들링됨):
    pyodbc
    pymysql
    openpyxl
"""

import sys
import os
import re
import json
import getpass
import shutil
import unicodedata
try:
    import msvcrt  # Windows 전용 - 별표(*) 마스킹 비밀번호 입력에 사용
except ImportError:
    msvcrt = None
import datetime
import socket
import platform
import traceback
import time
from copy import copy
from collections import namedtuple

import pyodbc
import pymysql
import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.styles import Alignment


# =========================================================
# 0. 오류 로그 (error_log.txt)
# =========================================================
# 모든 단계(설정, 입력, 접속, 조회, 파일 읽기/쓰기, SQL 생성, 안전장치 차단, 예상 못 한 예외)의 오류를 한 파일에 자세히 누적 기록한다.
#   - 파일 이름: config.ini [spec_export] error_log_file (기본 error_log.txt, exe와 같은 폴더). 5MB를 넘으면 error_log.old.txt로 바꾸고 새로 시작한다.
#   - 비밀번호는 절대 기록하지 않는다. 입력한 비밀번호는 register_secret()으로 등록되어 어디에 섞여 있어도 ***로 가려지고,
#     PWD=, password= 같은 모양도 값과 상관없이 가려진다(연결 문자열, 오류 메시지, 스택 모두).
#   - 로그를 쓰다가 실패해도(폴더 권한, 디스크 가득 등) 도구는 멈추지 않는다.
#   - 접속 실패는 원인을 가릴 진단 정보(서버 이름 해석, 포트 연결, 설치된 ODBC 드라이버 등)와 함께 남긴다.
#   - 같은 예외는 여러 단계를 거쳐 올라와도 한 번만 기록한다.

CONNECT_TIMEOUT_SECONDS = 15           # DB 접속 시간 제한(초). 응답이 없을 때 끝없이 기다리지 않고 오류로 남기기 위함
ERROR_LOG_MAX_BYTES = 5 * 1024 * 1024  # 오류 로그가 이 크기를 넘으면 .old 파일로 바꾸고 새로 시작
_ERR_STACK_MAX = 12000                 # 스택 정보 최대 글자 수(뒤쪽 = 실제 오류 위치를 남김)
_ZIP_MAGIC = b"PK\x03\x04"                         # 정상 xlsx(ZIP)의 첫 4바이트
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"    # OLE2 컨테이너(문서 보안(DRM)/암호로 보호된 xlsx도 이 모양)의 첫 8바이트
_ERR = {"run_id": None, "header": False, "menu": "", "stage": "", "ctx": {}, "secrets": set(),
        "errors": 0, "warnings": 0, "write_failed": False, "pointed": False, "vt_failed": False}

_SECRET_KEY_RE = re.compile(r"(?i)(\b(?:pwd|password|passwd)\s*=\s*)(\{[^}]*\}|[^;\s]*)")
_URL_CRED_RE = re.compile(r"(?i)(\b[a-z][a-z0-9+.\-]*://[^/\s:@]*:)([^@\s/]*)(@)")
_IDENTIFIED_BY_RE = re.compile(r"(?i)(identified\s+by\s+)'(?:[^']|'')*'")


def register_secret(value):
    """비밀번호를 등록한다. 이후 로그에 이 값이 어떤 모양으로 섞여 있어도 ***로 가려진다. 너무 짧은 값(3자 이하)은 일반 글자까지 가려서 등록하지 않는다."""
    v = "" if value is None else str(value)
    if len(v) >= 4:
        _ERR["secrets"].add(v)


def mask_secrets(text):
    """로그에 쓸 문자열에서 비밀번호를 가린다(등록된 값 먼저, 그다음 PWD=/password=/URL 자격 증명/IDENTIFIED BY 모양)."""
    t = "" if text is None else str(text)
    for sec in sorted(_ERR["secrets"], key=len, reverse=True):
        t = t.replace(sec, "***")
    t = _SECRET_KEY_RE.sub(lambda m: m.group(1) + "***", t)
    t = _URL_CRED_RE.sub(lambda m: m.group(1) + "***" + m.group(3), t)
    t = _IDENTIFIED_BY_RE.sub(lambda m: m.group(1) + "'***'", t)
    return t


def _err_run_id():
    if not _ERR["run_id"]:
        _ERR["run_id"] = datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + str(os.getpid())
    return _ERR["run_id"]


def set_menu(name):
    """지금 실행 중인 메뉴를 기록해 둔다(이후 모든 로그 항목에 붙는다)."""
    _ERR["menu"] = name
    _ERR["stage"] = ""
    _ERR["ctx"] = {}


def set_stage(stage, **ctx):
    """지금 단계와 대상(카탈로그, 파일, 테이블 등)을 기록해 둔다. 예상 못 한 예외가 나면 이 값이 로그에 붙는다."""
    _ERR["stage"] = stage
    _ERR["ctx"] = {k: v for k, v in ctx.items() if v not in (None, "")}


class log_stage:
    """with log_stage('조회', catalog='X'): ... 블록 안에서 난 예외를 단계/대상과 함께 기록하고 다시 던진다(블록이 끝나면 이전 단계로 복원)."""

    def __init__(self, stage, **ctx):
        self.stage, self.ctx = stage, ctx

    def __enter__(self):
        self.prev = (_ERR["stage"], dict(_ERR["ctx"]))
        set_stage(self.stage, **self.ctx)
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc is not None and not isinstance(exc, (SystemExit, KeyboardInterrupt)):
            log_error(f"{self.stage} 중 오류", exc=exc)
        _ERR["stage"], _ERR["ctx"] = self.prev
        return False


def describe_file_facts(path, check_xlsx=True):
    """파일의 존재, 크기, 수정 시각을 한 줄로 돌려준다. check_xlsx이면 앞 8바이트로 형식(정상 xlsx인지, 문서 보안(DRM) 등으로 보호된 파일인지)도 판정한다."""
    try:
        if not os.path.exists(path):
            return f"{path} | 파일이 없음"
        st = os.stat(path)
        with open(path, "rb") as f:
            head = f.read(8)
        if not check_xlsx:
            kind = None
        elif head[:4] == _ZIP_MAGIC:
            kind = "ZIP 형식(정상 xlsx 형태)"
        elif head[:8] == _OLE2_MAGIC:
            kind = "OLE2 컨테이너(문서 보안(DRM)/암호로 보호된 xlsx일 가능성 - 이 형식은 프로그램이 읽을 수 없음)"
        else:
            kind = "알 수 없는 형식"
        mtime = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        if kind is None:
            return f"{path} | 크기 {st.st_size:,}바이트 | 수정 {mtime}"
        return f"{path} | 크기 {st.st_size:,}바이트 | 수정 {mtime} | 앞 8바이트 {head.hex()} -> {kind}"
    except Exception as e:
        return f"{path} | 파일 상태를 읽지 못함: {e.__class__.__name__}: {e}"


def xlsx_open_hints(path, exc):
    """엑셀 파일을 열지 못했을 때 원인 후보를 알려 준다(사실을 확인한 것만)."""
    hints = []
    if not os.path.exists(path):
        hints.append("파일이 없음: 파일 이름과 위치(exe와 같은 폴더)를 확인")
        return hints
    try:
        with open(path, "rb") as f:
            head = f.read(8)
    except OSError:
        head = b""
    if head[:8] == _OLE2_MAGIC:
        hints.append("파일이 문서 보안(DRM)이나 암호로 보호된 형식(OLE2)임: 보안 해제본을 쓰거나 보안 예외 폴더에서 실행")
    elif head[:4] != _ZIP_MAGIC:
        hints.append("xlsx(ZIP) 형식이 아님: 파일이 손상되었거나 다른 형식(xls, csv 등)일 수 있음")
    if isinstance(exc, PermissionError):
        hints.append("다른 프로그램(엑셀 등)에서 파일이 열려 있거나 읽기 권한이 없음")
    return hints


def _env_lines():
    """한 번 실행에서 첫 로그 항목 앞에 한 번만 붙이는 실행 환경 정보."""
    lines = []

    def add(label, fn):
        try:
            lines.append(f"  {label}: {fn()}")
        except Exception as e:
            lines.append(f"  {label}: (확인 실패 {e.__class__.__name__})")

    add("실행 파일", lambda: describe_file_facts(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__), check_xlsx=False))
    add("exe로 실행", lambda: "예" if getattr(sys, "frozen", False) else "아니오(파이썬 소스)")
    add("실행 폴더", lambda: get_base_dir())
    add("작업 폴더", lambda: os.getcwd())
    add("Python", lambda: sys.version.split()[0] + " " + platform.architecture()[0])
    add("OS", lambda: platform.platform())
    add("PC 이름", lambda: socket.gethostname())
    add("Windows/OS 계정", lambda: getpass.getuser())
    add("라이브러리", lambda: f"pyodbc {getattr(pyodbc, 'version', '?')}, pymysql {getattr(pymysql, '__version__', '?')}, openpyxl {getattr(openpyxl, '__version__', '?')}")
    add("config.ini", lambda: describe_file_facts(resolve_path(CONFIG_FILENAME), check_xlsx=False))
    add("적용된 설정", lambda: ", ".join(f"{k}={RUNTIME.get(k)}" for k in DEFAULT_TOOL_SETTINGS))
    if _ERR["vt_failed"]:
        lines.append("  콘솔: 가상 터미널 모드를 켜지 못함(비밀번호 가림 표시가 일부 환경에서 다르게 보일 수 있음)")
    return lines


def _error_log_path():
    return resolve_path(RUNTIME.get("error_log_file") or DEFAULT_TOOL_SETTINGS["error_log_file"])


def _rotate_error_log_if_needed():
    """로그 파일이 ERROR_LOG_MAX_BYTES를 넘으면 .old 파일로 바꾼다(이전 .old는 덮어씀). 바뀌면 새 파일에 실행 환경 정보를 다시 쓰도록 표시한다."""
    path = _error_log_path()
    try:
        if os.path.exists(path) and os.path.getsize(path) > ERROR_LOG_MAX_BYTES:
            stem, ext = os.path.splitext(path)
            os.replace(path, stem + ".old" + ext)
            _ERR["header"] = False
    except OSError:
        pass


def _append_error_log(text):
    """로그 파일에 이어 쓴다. 성공하면 True. 실패해도 예외를 던지지 않고 한 번만 화면에 알린다(False)."""
    path = _error_log_path()
    try:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return True
    except Exception as e:
        if not _ERR["write_failed"]:
            _ERR["write_failed"] = True
            print(f"[알림] 오류 로그 파일에 기록하지 못했습니다({path}): {e.__class__.__name__}: {e}")
        return False


def exception_details(exc):
    """예외의 종류, 메시지, 인자, DB 오류 번호(SQLSTATE/네이티브 코드/MySQL 오류 번호), 원인 예외를 줄 목록으로 푼다(비밀번호는 가려짐)."""
    lines, seen, e, depth = [], set(), exc, 0
    while e is not None and id(e) not in seen and depth < 4:
        seen.add(id(e))
        lines.append(f"{type(e).__module__}.{type(e).__name__}: {mask_secrets(str(e))}")
        args = getattr(e, "args", ()) or ()
        if len(args) > 1:
            lines.append(f"  args: {mask_secrets(repr(args))}")
        if args and isinstance(args[0], int):
            lines.append(f"  오류 번호: {args[0]}")
        if args and isinstance(args[0], str) and re.fullmatch(r"[0-9A-Z]{5}", args[0]):
            lines.append(f"  SQLSTATE: {args[0]}")
        native = re.search(r"\((\d{3,6})\)", str(e))
        if native and not (args and isinstance(args[0], int)):
            lines.append(f"  네이티브 오류 코드(메시지에서 읽음): {native.group(1)}")
        e = e.__cause__ or e.__context__
        depth += 1
        if e is not None:
            lines.append("  (원인이 된 예외)")
    return lines


def log_event(level, message, exc=None, extra_lines=None, hints=None, **ctx):
    """오류 로그에 항목 하나를 쓴다. level: ERROR | WARN. 반환: 기록했으면 True. 어떤 경우에도 예외를 던지지 않는다."""
    try:
        if exc is not None and level == "ERROR" and getattr(exc, "_se_logged", False):
            return False
        _rotate_error_log_if_needed()
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        lines = ["=" * 78,
                 f"[{ts}] {level} | 실행ID {_err_run_id()} | {_ERR['menu'] or '(메뉴 선택 전)'} | 단계: {_ERR['stage'] or '-'}",
                 f"메시지: {mask_secrets(message)}"]
        merged = dict(_ERR["ctx"])
        merged.update({k: v for k, v in ctx.items() if v not in (None, "")})
        if merged:
            lines.append("대상/조건: " + ", ".join(f"{k}={mask_secrets(v)}" for k, v in merged.items()))
        if exc is not None:
            lines.append("오류:")
            lines += ["  " + x for x in exception_details(exc)]
        for x in extra_lines or []:
            lines.append(mask_secrets(x))
        if hints:
            lines.append("원인 후보(진단 힌트 - 확인된 사실에서 추정한 것이며 확정이 아님):")
            lines += [f"  - {mask_secrets(h)}" for h in hints]
        if exc is not None and getattr(exc, "__traceback__", None):
            tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            lines.append("스택:")
            lines.append(mask_secrets(tb[-_ERR_STACK_MAX:]).rstrip("\n"))
        text = "\n".join(lines) + "\n\n"
        with_header = not _ERR["header"]
        if with_header:
            text = "#" * 78 + "\n# 실행 환경 (실행ID " + _err_run_id() + ")\n" + "\n".join(_env_lines()) + "\n" + "#" * 78 + "\n" + text
        if not _append_error_log(text):
            return False   # 쓰지 못했으면 건수에 세지 않는다(요약이 없는 파일을 가리키지 않도록)
        if with_header:
            _ERR["header"] = True
        _ERR["errors" if level == "ERROR" else "warnings"] += 1
        if exc is not None:
            try:
                exc._se_logged = True
            except Exception:
                pass
        return True
    except Exception:
        return False


def log_error(message, exc=None, extra_lines=None, hints=None, **ctx):
    return log_event("ERROR", message, exc=exc, extra_lines=extra_lines, hints=hints, **ctx)


def log_warning(message, exc=None, extra_lines=None, hints=None, **ctx):
    return log_event("WARN", message, exc=exc, extra_lines=extra_lines, hints=hints, **ctx)


def report_error(message, exc=None, level="ERROR", extra_lines=None, hints=None, **ctx):
    """화면에 [오류]를 출력하고 오류 로그에도 남긴다. 첫 오류 때만 로그 파일 위치를 한 줄 알려 준다."""
    print(f"[오류] {message}" + (f": {exc}" if exc is not None else ""))
    log_event(level, message, exc=exc, extra_lines=extra_lines, hints=hints, **ctx)
    if not _ERR["pointed"] and (_ERR["errors"] or _ERR["warnings"]):
        _ERR["pointed"] = True
        print(f"  (자세한 내용은 {os.path.basename(_error_log_path())}에 기록했습니다 - 실행ID {_err_run_id()})")


def error_log_summary():
    """프로그램이 끝나기 전에 이번 실행에서 기록된 오류/경고 건수를 알려 준다(없으면 아무것도 출력하지 않는다)."""
    if _ERR["errors"] or _ERR["warnings"]:
        print(f"\n[오류 로그] 이번 실행에서 오류 {_ERR['errors']}건, 경고 {_ERR['warnings']}건을 {os.path.basename(_error_log_path())}에 기록했습니다 "
              f"(실행ID {_err_run_id()}). 문제를 알릴 때 이 파일을 함께 보내 주세요.")


def parse_server_address(server):
    """MS SQL 서버 문자열(tcp:호스트,포트 / 호스트,포트 / 호스트\\인스턴스 / 호스트)을 (호스트, 포트 또는 None, 인스턴스 또는 None)으로 푼다."""
    s = str(server or "").strip()
    if s.lower().startswith("tcp:"):
        s = s[4:]
    port, instance = None, None
    if "," in s:
        s, p = s.rsplit(",", 1)
        port = int(p) if p.strip().isdigit() else None
    if "\\" in s:
        s, instance = s.split("\\", 1)
    return s.strip(), port, (instance.strip() if instance else None)


def diagnose_connection(host, port, timeout=3.0):
    """접속이 실패했을 때만 부른다. 서버 이름 해석과 포트 연결을 확인해서 (줄 목록, 사실 dict)를 돌려준다. 어떤 경우에도 예외를 던지지 않는다."""
    lines, facts = [], {}
    try:
        t0 = time.time()
        try:
            infos = socket.getaddrinfo(host, port or 0, type=socket.SOCK_STREAM)
            addrs = []
            for info in infos:
                if info[4][0] not in addrs:
                    addrs.append(info[4][0])
            lines.append(f"서버 이름 해석({host}): 성공 -> {', '.join(addrs[:4])} ({int((time.time() - t0) * 1000)}ms)")
            facts["dns"] = True
        except Exception as e:
            lines.append(f"서버 이름 해석({host}): 실패 ({e.__class__.__name__}: {e})")
            facts["dns"] = False
            return lines, facts
        if port:
            t1 = time.time()
            try:
                sock = socket.create_connection((host, port), timeout=timeout)
                sock.close()
                lines.append(f"포트 연결 확인({host}:{port}): 연결됨 ({int((time.time() - t1) * 1000)}ms)")
                facts["tcp"] = "ok"
            except socket.timeout:
                lines.append(f"포트 연결 확인({host}:{port}): 시간 초과({timeout:g}초)")
                facts["tcp"] = "timeout"
            except ConnectionRefusedError:
                lines.append(f"포트 연결 확인({host}:{port}): 연결이 거부됨")
                facts["tcp"] = "refused"
            except OSError as e:
                lines.append(f"포트 연결 확인({host}:{port}): 실패 ({e.__class__.__name__}: {e})")
                facts["tcp"] = "error"
        else:
            lines.append("포트 연결 확인: 포트를 알 수 없어 생략(이름 있는 인스턴스는 SQL Browser가 포트를 알려 줌)")
    except Exception as e:
        lines.append(f"진단 중 예기치 않은 오류: {e.__class__.__name__}: {e}")
    return lines, facts


def connection_hints(engine, exc, facts):
    """접속 오류의 원인 후보를 확인된 사실(진단 결과, 오류 번호, 메시지)에서만 뽑는다."""
    hints = []
    msg = f"{exc} {getattr(exc, 'args', '')}"
    low = msg.lower()
    args = getattr(exc, "args", ()) or ()
    errno = args[0] if args and isinstance(args[0], int) else None
    if facts.get("dns") is False:
        hints.append("서버 이름을 찾지 못함: 서버 이름 오타, DNS, VPN/사내망 연결을 확인")
    elif facts.get("tcp") == "timeout":
        hints.append("서버 이름은 찾았지만 포트로 연결되지 않음(시간 초과): 방화벽/보안그룹/VPN 차단 또는 서버 중지 가능성")
    elif facts.get("tcp") == "refused":
        hints.append("포트 연결이 거부됨: 포트 번호, DB 서비스 실행 여부, 방화벽을 확인")
    elif facts.get("tcp") == "ok":
        hints.append("네트워크는 서버 포트까지 도달함: 아래 오류는 인증/권한/암호화/드라이버 쪽일 가능성이 큼")
    if engine == "mssql":
        if "18456" in msg or "login failed" in low:
            hints.append("로그인 실패(18456): 계정/비밀번호/권한 확인. Windows 인증이면 이 PC의 로그인 계정이 DB에 등록되어 있는지 확인")
        if "4060" in msg or "cannot open database" in low:
            hints.append("로그인은 됐지만 해당 DB를 열 수 없음(4060): DB 이름 오류 또는 그 DB에 대한 접근 권한 없음")
        if "im002" in low or "data source name not found" in low or "드라이버를 찾을 수 없" in msg:
            hints.append("ODBC 드라이버를 찾지 못함: 'ODBC Driver 17/18 for SQL Server' 설치 여부와 이름을 확인(오류 항목의 설치된 드라이버 목록 참고)")
        if "hyt00" in low or "login timeout" in low or "timeout expired" in low:
            hints.append("로그인 시간 초과: 서버 응답 지연, 방화벽, 서버 부하 가능성")
        if "certificate" in low or "ssl" in low or "2146893019" in msg:
            hints.append("서버 인증서/암호화 문제: 서버 인증서를 신뢰할 수 없거나 암호화 설정이 맞지 않음(드라이버 18은 기본 암호화)")
        if "08001" in msg or "could not open a connection" in low or "named pipes" in low:
            hints.append("서버에 연결하지 못함(08001): 서버 이름/포트/인스턴스, SQL Server 서비스와 TCP/IP 사용 설정, 방화벽을 확인")
    else:
        if errno == 1045 or "access denied for user" in low:
            hints.append("MySQL 로그인 거부(1045): 계정/비밀번호 또는 접속 허용 호스트(계정의 @호스트) 확인")
        if errno in (2002, 2003) or "can't connect" in low:
            hints.append("MySQL 서버에 연결하지 못함(2002/2003): 호스트/포트, 서비스 실행 여부, 방화벽 확인")
        if errno == 1049 or "unknown database" in low:
            hints.append("없는 데이터베이스(1049): 데이터베이스 이름 확인")
        if errno == 1044:
            hints.append("그 데이터베이스에 대한 권한이 없음(1044)")
        if errno in (2013, 2006) or "lost connection" in low:
            hints.append("연결이 중간에 끊김(2013/2006): 네트워크 불안정, 서버 타임아웃, 방화벽 가능성")
        if "cryptography" in low and ("sha256_password" in low or "caching_sha2_password" in low):
            hints.append("MySQL 8의 caching_sha2_password 인증에는 'cryptography' 패키지가 필요한데 이 실행 파일에 포함되지 않았을 수 있음")
        if errno == 2026 or "ssl" in low:
            hints.append("SSL/암호화 연결 문제(2026): 서버의 SSL 설정과 클라이언트 설정이 맞지 않음")
    return hints


def log_connection_failure(engine, exc, host, port=None, database=None, user=None, auth=None, instance=None, driver=None, conn_str=None, elapsed=None, extra_lines=None):
    """DB 접속 실패를 진단 정보와 함께 오류 로그에 남긴다(비밀번호는 가려짐). 이미 기록된 예외면 다시 쓰지 않는다."""
    try:
        if getattr(exc, "_se_logged", False):
            return False
        if port is None and not instance and engine == "mssql":
            port_for_check = 1433   # 포트 지정이 없는 기본 인스턴스는 1433
        else:
            port_for_check = port
        diag, facts = diagnose_connection(host, port_for_check) if host else ([], {})
        lines = [f"접속 대상: 엔진={engine}, 서버/호스트={host}" + (f", 포트={port}" if port else "") + (f", 인스턴스={instance}" if instance else "")
                 + f", DB={database}, 인증={auth}, 사용자={user or '(Windows 통합 인증: 이 PC의 로그인 계정)'}"]
        if driver:
            lines.append(f"사용한 ODBC 드라이버: {driver}")
        if engine == "mssql":
            try:
                lines.append(f"설치된 ODBC 드라이버 목록: {pyodbc.drivers()}")
            except Exception as e:
                lines.append(f"설치된 ODBC 드라이버 목록을 읽지 못함: {e.__class__.__name__}: {e}")
        if conn_str:
            lines.append(f"연결 문자열(비밀번호 가림): {conn_str}")
        if elapsed is not None:
            lines.append(f"접속 시도 소요 시간: {elapsed:.1f}초 (시간 제한 {CONNECT_TIMEOUT_SECONDS}초)")
        lines += ["진단: " + d for d in diag]
        lines += list(extra_lines or [])
        return log_error(f"DB 접속 실패 ({'MS SQL Server' if engine == 'mssql' else 'MySQL'})", exc=exc, extra_lines=lines, hints=connection_hints(engine, exc, facts))
    except Exception:
        return False


def save_workbook_logged(wb, path):
    """엑셀 저장. 실패하면(대개 파일이 엑셀에서 열려 있거나 폴더 권한 문제) 오류 로그에 남기고 예외를 그대로 다시 던진다."""
    try:
        wb.save(path)
    except Exception as e:
        hints = []
        if isinstance(e, PermissionError):
            hints.append("저장할 파일이 엑셀 등 다른 프로그램에서 열려 있거나 폴더에 쓰기 권한이 없음")
        log_error("엑셀 파일 저장 실패", exc=e, hints=hints, file=path)
        raise


# =========================================================
# 1. 사용자 입력
# =========================================================

def get_base_dir():
    """
    exe(PyInstaller onefile로 빌드된 경우) 또는 .py 스크립트가 위치한 폴더를 반환.
    실행할 때의 현재 작업 디렉토리(cwd)와 무관하게, 항상 exe/스크립트와 같은 폴더를
    기준으로 파일을 찾도록 하기 위함 (config.ini, style_template.xlsx, 입출력 파일 등).
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def resolve_path(filename):
    """
    filename이 절대경로면 그대로, 상대경로면 get_base_dir() 기준으로 합쳐서 반환.
    """
    if os.path.isabs(filename):
        return filename
    return os.path.join(get_base_dir(), filename)


def _display_width(text):
    """
    터미널에서 문자열이 차지하는 실제 표시 폭(칸 수)을 계산.
    한글 등 동아시아 전각(Wide/Fullwidth) 문자는 2칸으로 계산해야
    줄바꿈 줄 수 계산이 정확해진다 (한 글자를 1칸으로 잘못 세면 실제보다
    적은 줄로 계산돼서 위쪽 줄이 안 지워지는 원인이 된다).
    """
    width = 0
    for ch in text:
        east_asian = unicodedata.east_asian_width(ch)
        width += 2 if east_asian in ("W", "F") else 1
    return width


def _wrapped_row_count(text, terminal_width):
    """text가 실제 터미널 폭 기준으로 몇 줄로 줄바꿈되어 보이는지 계산 (최소 1줄)."""
    if terminal_width <= 0:
        return 1
    width = _display_width(text)
    return max(1, -(-width // terminal_width))  # 올림 나눗셈(ceil)


def _enable_vt_mode():
    """Windows 콘솔에서 ANSI 커서 제어(줄 지우기/커서 이동)를 쓸 수 있게 켠다.
    실패해도(구형 콘솔 등) 조용히 False만 반환 - 마스킹 덮어쓰기만 생략되고 입력 자체는 정상."""
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            _ERR["vt_failed"] = True
            return False
        ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
        ok_ = bool(kernel32.SetConsoleMode(handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING))
        _ERR["vt_failed"] = not ok_
        return ok_
    except Exception:
        _ERR["vt_failed"] = True   # 실패해도 도구는 정상 동작한다. 오류 로그의 '실행 환경'에만 남긴다
        return False


def _ask_password_raw(prompt):
    """
    비밀번호 입력. 타이핑/붙여넣기(Ctrl+V, 마우스 우클릭 붙여넣기) 전부 표준 input()으로
    그대로 받는다 - 이 방식은 어떤 터미널에서든 붙여넣기가 100% 정상 동작한다
    (한 글자씩 가로채는 방식은 터미널에 따라 붙여넣기가 개별 키 입력으로 전달되지
    않아 누락될 수 있어서 이 방식으로 바꿈).
    Enter를 누른 직후, 방금 화면에 보였던 줄(들)을 커서를 올려 별표(*)로 덮어써서
    입력한 글자 수는 확인 가능하되 실제 값은 남지 않게 한다.

    프롬프트+비밀번호가 터미널 폭을 넘어 2줄 이상으로 줄바꿈되는 경우, 한 줄만 지우면
    위쪽 줄에 실제 비밀번호 글자가 그대로 남는 버그가 있었다 (SQL 비밀번호는 40자를
    넘는 경우가 흔하고, 한글 프롬프트는 표시 폭이 더 빨리 차서 실제로 터질 수 있는
    보안성 UX 버그였음). 실제 줄바꿈 줄 수(_wrapped_row_count)를 계산해서 그만큼
    커서를 올리고, \x1b[0J(커서~화면 끝 전부 지우기)로 몇 줄이 랩되든 전부 지운다.

    (Enter 누르기 전까지는 순간적으로 원문이 화면에 보일 수 있음 - 실시간 마스킹과
    붙여넣기 완벽 지원을 동시에 만족하는 터미널 독립적 방법이 없어 택한 절충안)
    msvcrt를 못 쓰는 환경(Windows 아님 등)이면 getpass로 안전하게 대체.
    """
    if msvcrt is None:
        return getpass.getpass(prompt)

    raw = input(prompt)
    if _enable_vt_mode():
        try:
            terminal_width = shutil.get_terminal_size().columns
        except Exception:
            terminal_width = 80
        row_count = _wrapped_row_count(prompt + raw, terminal_width)
        masked = "*" * len(raw)
        print(f"\x1b[{row_count}A\x1b[0J{prompt}{masked}", flush=True)
    return raw


def ask_password(prompt):
    """비밀번호를 입력받아 돌려주고, 오류 로그에서 가려지도록 등록한다(입력 방식은 _ask_password_raw 참고)."""
    value = _ask_password_raw(prompt)
    register_secret(value)
    return value


def ask(prompt, default=None):
    suffix = f" [{default}]" if default else ""
    val = input(f"{prompt}{suffix}: ").strip()
    return val if val else (default or "")


def parse_patterns(raw):
    """콤마로 구분된 패턴 문자열 -> 리스트. 빈 입력이면 빈 리스트.
    '*' 는 SQL LIKE 와일드카드 '%' 로 자동 변환 (편의상 두 표기 모두 허용)."""
    if not raw:
        return []
    return [p.strip().replace("*", "%") for p in raw.split(",") if p.strip()]


CONFIG_FILENAME = "config.ini"

# FK 표기 기본값 (config.ini의 fk_property_name / fk_relation_sep / fk_ref_sep / fk_multi_sep로 변경 가능)
FK_DEFAULTS = {"property_name": "FK_Ref", "relation_sep": ":", "ref_sep": ".", "multi_sep": ","}


def _read_text_flexible(path):
    """
    텍스트 설정 파일을 읽는다. UTF-8(BOM 유무 무관)을 먼저 시도하고, 한글 Windows 메모장 구버전처럼
    CP949로 저장된 파일이면 CP949로 다시 읽는다 (주석에 한글을 적었을 때 시작하자마자
    UnicodeDecodeError로 죽는 것을 막는다). 파일이 없으면 FileNotFoundError.
    """
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------
# config.ini 형식 (서버 비교 로직과 같은 섹션 방식)
#
#   [spec_export]   이 도구 전용 값 (dbms, system_name, 파일 이름, 스키마/관리 테이블 이름, FK 표기)
#   [mssql]         MS SQL Server 기본값: catalog, table_include/exclude, proc_include/exclude, view_include/exclude
#   [mysql]         MySQL 기본값 (같은 키)
#
# - [mssql]/[mysql]에는 서버 비교 로직과 같은 키만 쓴다. 이 도구 전용 값은 [spec_export]에 둬서,
#   두 도구가 같은 폴더의 config.ini를 같이 읽어도 서로의 키와 충돌하지 않는다.
# - 값 결정 순서: 선택한 엔진 섹션에 키가 있으면(빈 값 포함) 그 값 -> 없으면 옛 평면 키
#   (섹션 헤더 앞에 쓴 key: value, 이전 버전 config.ini 호환) -> 없으면 비어 있음(전체 대상).
# - 모르는 섹션/키(예: 다른 도구의 [other], table_type_include)는 조용히 무시한다.
# - 주석은 줄 맨 앞의 '#' 또는 ';'. 구분자는 첫 ':' 또는 '='. 섹션 이름은 대소문자 무시.
# ---------------------------------------------------------

_ENGINES = ("mssql", "mysql")
_ENGINE_PATTERN_KEYS = ("catalog", "table_include", "table_exclude", "proc_include", "proc_exclude",
                        "view_include", "view_exclude", "table_type_include", "table_type_exclude")
_TOOL_SECTION = "spec_export"
_SECTION_RE = re.compile(r"^\[\s*([^\]]+?)\s*\]\s*(?:[#;].*)?$")

# 도구 전용 설정의 기본값 (config.ini [spec_export]에서 바꿀 수 있다)
DEFAULT_TOOL_SETTINGS = {
    "system_name": "Golfzon Live Service",
    "reflect_input_file": "Golfzon_Live_Description.xlsx",
    "style_template_file": "style_template.xlsx",
    "erwin_template_file": "erwin_template.xlsx",
    "del_log_file": "del_log.txt",
    "fk_log_file": "fk_log.txt",
    "error_log_file": "error_log.txt",
    "mssql_schema": "dbo",
    "erwin_view_pk": "",
}

# MySQL 설명/FK/논리명을 저장하는 관리 테이블 이름. DB에 저장되는 이름표라서 바꾸면 이미 저장한 값을 못 찾으므로 config.ini에서 바꿀 수 없다(고정 상수).
MYSQL_META_TABLE = "Schema_Description"

# 실행 중 적용되는 설정. apply_config()가 config.ini 기준으로 채운다 (기본값은 위와 같음).
RUNTIME = dict(DEFAULT_TOOL_SETTINGS)
RUNTIME["mysql_meta_table"] = MYSQL_META_TABLE   # 고정값(config.ini 대상 아님). 코드 곳곳이 RUNTIME으로 읽는다.
RUNTIME["fk"] = dict(FK_DEFAULTS)

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# 이 도구가 아는 키. table_type_*는 MS SQL 전용(MySQL에는 사용자 지정 테이블 형식이 없어서 [mysql]에 써도 쓰이지 않는다).
_ENGINE_SECTION_KEYS = set(_ENGINE_PATTERN_KEYS)
_TOOL_SECTION_KEYS = {"dbms"} | set(DEFAULT_TOOL_SETTINGS)
# 예전 버전의 config.ini에 있던 키. 이제 코드의 고정값이라 값을 바꿀 수 없다(저장된 이름표/표기를 바꾸면 이미 저장한 값을 못 찾으므로). 남아 있어도 오류 없이 무시하고 안내만 한다.
_DEPRECATED_TOOL_KEYS = {"mysql_meta_table", "fk_property_name", "fk_relation_sep", "fk_ref_sep", "fk_multi_sep"}
_WARNINGS_KEY = "\x00warnings"  # parse_config_file 결과에 경고 목록을 같이 담는 내부 키


def parse_config_file(path=CONFIG_FILENAME):
    """
    config.ini를 섹션별 dict로 읽는다. 반환: {"": {섹션 앞의 평면 키...}, "mssql": {...}, "mysql": {...}, ...}
    섹션 이름과 키는 소문자로 정규화한다. 파일이 없으면 빈 구조를 돌려준다.
    """
    sections = {"": {}}
    try:
        text = _read_text_flexible(resolve_path(path))
    except FileNotFoundError:
        return sections

    warnings = sections.setdefault(_WARNINGS_KEY, [])
    current = ""
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        m = _SECTION_RE.match(line)
        if m:
            current = m.group(1).strip().lower()
            sections.setdefault(current, {})
            continue
        positions = [i for i in (line.find(":"), line.find("=")) if i >= 0]
        if not positions:
            if current in ("", "mssql", "mysql", _TOOL_SECTION):  # 다른 도구의 섹션 안의 줄은 우리가 판단할 수 없다
                warnings.append(f"{lineno}번째 줄을 해석할 수 없음('키: 값' 형식이 아님): {line[:40]!r}")
            continue
        i = min(positions)
        key = line[:i].strip().lower()
        value = line[i + 1:].strip()
        if not key:
            continue
        where = f"[{current}] " if current else ""
        if re.search(r"\s[#;]", value):
            warnings.append(f"{lineno}번째 줄 {where}{key}: 값에 ' #' 또는 ' ;'가 있음 - 줄 끝 주석은 지원하지 않으며 값의 일부로 읽힘. "
                            f"주석은 줄 맨 앞에 쓰세요: {value[:40]!r}")
        if current in ("mssql", "mysql") and key not in _ENGINE_SECTION_KEYS:
            hint = " ([spec_export] 섹션에 써야 하는 이 도구 전용 키)" if key in _TOOL_SECTION_KEYS else " (오타인지 확인)"
            warnings.append(f"{lineno}번째 줄 [{current}] 알 수 없는 키 '{key}'{hint}")
        elif current == _TOOL_SECTION and key in _DEPRECATED_TOOL_KEYS:
            warnings.append(f"{lineno}번째 줄 [{_TOOL_SECTION}] '{key}'은(는) 더 이상 사용하지 않는 키(고정값이라 무시됨). config.ini에서 지워도 됩니다")
        elif current == _TOOL_SECTION and key not in _TOOL_SECTION_KEYS:
            warnings.append(f"{lineno}번째 줄 [{_TOOL_SECTION}] 알 수 없는 키 '{key}' (오타인지 확인)")
        sections[current][key] = value
    return sections


def resolve_config(sections, engine=None):
    """
    parse_config_file() 결과에서 선택한 엔진 기준의 설정 dict를 만든다.
    engine이 None이면 [spec_export]의 dbms(기본 mssql)를 엔진으로 쓴다.
    반환 키: dbms, engine, catalog, table_include, table_exclude, proc_include, proc_exclude,
             view_include, view_exclude (패턴 키는 리스트), system_name, reflect_input_file,
             style_template_file, erwin_template_file, del_log_file, fk_log_file, error_log_file,
             mssql_schema, erwin_view_pk (문자열, 비어 있으면 기본값)
    """
    flat = sections.get("", {})
    tool = sections.get(_TOOL_SECTION, {})

    def tool_value(key):
        return (tool[key] if key in tool else flat.get(key, "")).strip()

    dbms = tool_value("dbms").lower()
    if dbms not in _ENGINES:
        dbms = "mssql"
    eng = engine if engine in _ENGINES else dbms

    result = {"dbms": dbms, "engine": eng, "config_warnings": list(sections.get(_WARNINGS_KEY, []))}
    engine_section = sections.get(eng, {})
    for key in _ENGINE_PATTERN_KEYS:
        if key in engine_section:
            raw = engine_section[key]
        else:
            raw = flat.get(key, "")
        result[key] = parse_patterns(raw)

    for key, default in DEFAULT_TOOL_SETTINGS.items():
        result[key] = tool_value(key) or default
    return result


def load_config(path=CONFIG_FILENAME, engine=None):
    """config.ini를 읽어 선택한 엔진 기준의 설정 dict로 돌려준다 (자세한 키는 resolve_config 참고)."""
    return resolve_config(parse_config_file(path), engine)


def get_tool_settings(config):
    """
    도구 전용 설정을 검증한다. 잘못된 값은 기본값으로 되돌리고 이유를 warnings로 돌려준다.
    SQL 문장에 그대로 들어가는 mssql_schema는 영문·숫자·_ 만 허용한다
    (이름에 따옴표나 공백이 들어가 SQL 구조가 바뀌는 것을 막기 위함).
    erwin_view_pk는 '뷰이름=컬럼' 목록(쉼표 구분)이며, 형식이 틀린 항목은 알리고 건너뛴다.
    반환: (settings dict, [경고 문자열, ...])
    """
    settings = dict(DEFAULT_TOOL_SETTINGS)
    warnings = []
    for key in ("system_name", "reflect_input_file", "style_template_file", "erwin_template_file", "del_log_file", "fk_log_file", "error_log_file"):
        value = str(config.get(key, "") or "").strip()
        if value:
            settings[key] = value
    view_pk_text = str(config.get("erwin_view_pk", "") or "").strip()
    if view_pk_text:
        parsed, bad_items = parse_erwin_view_pk(view_pk_text)
        settings["erwin_view_pk"] = view_pk_text
        for item in bad_items:
            warnings.append(f"erwin_view_pk의 '{item}'은(는) '뷰이름=컬럼' 형식이 아니어서 무시함")
    for key, max_len in (("mssql_schema", 128),):
        value = str(config.get(key, "") or "").strip()
        if not value:
            continue
        if _IDENT_RE.match(value) and len(value) <= max_len:
            settings[key] = value
        else:
            warnings.append(f"{key} '{value}'은(는) 영문/숫자/_ 로만 {max_len}자 이내로 써야 함 -> 기본값 '{DEFAULT_TOOL_SETTINGS[key]}' 사용")
    return settings, warnings


def parse_erwin_view_pk(text):
    """
    erwin_view_pk('뷰이름=컬럼, 뷰이름=컬럼 ...')를 {뷰 이름(소문자): [컬럼, ...]}로 푼다.
    같은 뷰를 여러 번 쓰면 컬럼이 순서대로 쌓인다(복합 PK). 반환: (dict, [형식이 틀린 항목 문자열])
    """
    result, bad = {}, []
    for item in str(text or "").split(","):
        item = item.strip()
        if not item:
            continue
        name, sep, col = item.partition("=")
        name, col = name.strip(), col.strip()
        if not sep or not name or not col:
            bad.append(item)
            continue
        result.setdefault(name.lower(), []).append(col)
    return result, bad


def apply_config(config, show_warnings=True):
    """
    config 값을 검증해서 실행 중 설정(RUNTIME)에 적용한다. 반환: (도구 설정, FK 설정)
    """
    settings, w1 = get_tool_settings(config)
    fk_settings, w2 = get_fk_settings(config)
    RUNTIME.update(settings)
    RUNTIME["fk"] = fk_settings
    all_warnings = config.get("config_warnings", []) + w1 + w2
    if all_warnings:
        with log_stage("설정(config.ini 읽기)"):
            for w in all_warnings:
                log_warning(f"설정 경고: {w}")
    if show_warnings:
        for w in all_warnings:
            print(f"[설정 경고] {w}")
    return settings, fk_settings


def format_pattern_list(patterns):
    """리스트 -> 화면/기본값 표시용 콤마 문자열"""
    return ",".join(patterns) if patterns else ""


# =========================================================
# FK 표기 규칙 (논리 FK 정보를 엑셀 <-> DB 메타데이터로 오가게 하기 위한 파서)
#
# 최우선 원칙: 실제 테이블/컬럼 구조에는 어떤 영향도 주지 않는다.
#   - FK는 "이름 문자열"로만 저장한다 (MS SQL: 컬럼 Extended Property, MySQL: Schema_Description JSON).
#   - 물리 FK 제약(FOREIGN KEY / ADD CONSTRAINT 등)은 어떤 경우에도 만들지 않는다.
#   - 이를 코드로 강제하는 안전장치가 아래 check_metadata_only_sql()이다.
#
# 엑셀 FK 칸 표기:
#   단일 FK      : 부모테이블.부모컬럼                  예) orders.order_id
#   관계명 지정  : 관계명:부모테이블.부모컬럼           예) FK_ORDER_ITEM:orders.order_id
#   복합 FK      : 자식 컬럼마다 같은 관계명을 붙이고 컬럼 짝을 각각 적는다
#                    order_id 칸 -> FK_ORDER_ITEM:orders.order_id
#                    order_seq 칸 -> FK_ORDER_ITEM:orders.order_seq
#                  (짝 순서는 시트의 행 순서)
#   관계명 생략  : 그 칸 하나가 독립된 단일 FK
#   구분 문자는 config.ini의 fk_relation_sep(기본 ':'), fk_ref_sep(기본 '.')
#   스키마 접두(dbo.orders.order_id)는 지원하지 않는다 (스키마는 dbo 고정 가정).
# =========================================================

FkRef = namedtuple("FkRef", ["relation", "parent_table", "parent_column"])

# 엑셀 FK 열 머리글 = 그 블록이 FK를 처리하는 문서인지 알려주는 눈에 보이는 표식.
#   "FK"      : 전체 생성 문서. FK를 DB에서 읽어 채우고, 문서의 FK 칸을 DB에 반영한다.
#   "FK(제외)" : '설명 없는 항목만' 문서. 일부 컬럼/테이블만 들어 있어 FK를 확인하거나 지울 수 없으므로 FK는 다루지 않는다.
#                (논리명 열 J/K는 두 문서가 같다. 열 구성은 spec_layout, 행 선택은 select_rows_to_write 한 곳에서 정한다.)
# 블록마다 머리글 행에 들어 있어서 파일 이름을 바꾸거나 병합해도 유지된다. 문서 형식의 일부라서 config로 빼지 않는다
# (읽는 쪽과 쓰는 쪽이 어긋나면 안 되는 값이다).
# MS SQL Extended Property 값(sql_variant)에 nvarchar로 넣을 수 있는 최대 글자 수 (SQL Server 한계, 설정 대상 아님)
MSSQL_EXT_PROP_MAX_CHARS = 4000
FK_NAME_MAX_CHARS = 128   # FK 칸의 관계명/부모 테이블/부모 컬럼 각각의 최대 글자 수 (MS SQL 식별자 한계)
# 스냅샷 열: 전체 생성 문서의 Table Schema 블록 9번째 열(숨김). 문서를 뽑은 시점의 FK 칸 값을 그대로 기록해 두고,
# 반영 단계에서 "칸을 비웠는가"를 판단하는 기준으로 쓴다(스냅샷에 값이 있었는데 칸이 비면 삭제 후보).
# 블록의 머리글 행에 이 문자열이 있어야 스냅샷이 있는 블록으로 본다(없으면 비어 있어도 아무것도 지우지 않는다).
FK_SNAPSHOT_HEADER = "FK_Snapshot"
FK_SNAPSHOT_COLUMN = 9   # 1부터 센 열 번호 (I열)
FK_HEADER_ENABLED = "FK"
FK_HEADER_DISABLED = "FK(제외)"

FK_PROPERTY_NAME_MAX = 128  # sysname 최대 길이

# ---- 논리명(Logical Name): 테이블/컬럼의 논리 이름(한글 이름 등). 설명(Description)과 별개로 저장한다 ----
# DB에 저장되는 이름표라서 바꾸면 이미 저장한 값을 읽을 수 없게 되므로 config.ini 대상이 아니라 고정값이다.
LOGICAL_NAME_HEADER = "Logical Name"          # 명세서의 열 머리글(테이블 행의 라벨도 같은 글자)
LOGICAL_COLUMN = 10                           # 1부터 센 열 번호(J열). FK 스냅샷(I열, 숨김) 바로 다음
LOGICAL_SNAPSHOT_HEADER = "Logical_Snapshot"  # 문서를 뽑은 시점의 값(숨김). 이 머리글이 있어야 '칸을 비워 삭제'가 동작한다
LOGICAL_SNAPSHOT_COLUMN = 11                  # K열(숨김)
LOGICAL_PROPERTY_NAME = "Logical_Name"        # MS SQL: 테이블과 컬럼의 Extended Property 이름
LOGICAL_COLUMN_WIDTH = 30                     # 명세서 논리명 열(J)의 너비
LOGICAL_NAME_MAX_CHARS = 255                  # 논리명 최대 글자 수(ERwin의 이름 칸에 들어갈 수 있는 길이). 넘으면 그 칸은 저장하지 않고 알린다
_RESERVED_PROPERTY_NAMES = ("ms_description",)


class FkFormatError(ValueError):
    """FK 칸 표기가 규칙에 맞지 않을 때."""


def get_fk_settings(config=None):
    """
    FK 표기 설정(속성 이름, 구분 문자)을 돌려준다. 이 값들은 DB와 명세서에 저장되는 표기 규칙이라
    바꾸면 이미 저장한 값을 읽을 수 없게 되므로 config.ini 대상이 아니라 고정값(FK_DEFAULTS)이다.
    config 인자는 호출부 호환을 위해 받기만 하고 쓰지 않는다. 반환: (dict(FK_DEFAULTS), [])
    """
    return dict(FK_DEFAULTS), []


def parse_fk_cell(text, relation_sep=":", ref_sep="."):
    """
    엑셀 FK 칸 문자열 -> FkRef(relation, parent_table, parent_column). 빈 칸이면 None.
    규칙에 안 맞으면 FkFormatError.
    """
    if text is None:
        return None
    if not isinstance(text, str):
        # 숫자(1.2), 날짜 등이 문자열로 바뀌어 '부모테이블 1, 부모컬럼 2' 같은 엉뚱한 FK로 통과하는 것을 막는다.
        raise FkFormatError(f"문자열이 아닌 값({type(text).__name__})은 FK 표기로 쓸 수 없음 ({text!r})")
    s = text.strip()
    if not s:
        return None

    relation = None
    if relation_sep in s:
        rel, _, s = s.partition(relation_sep)
        relation = rel.strip()
        s = s.strip()
        if not relation:
            raise FkFormatError(f"관계명이 비어 있음 ('{text}')")
        if relation_sep in s:
            raise FkFormatError(f"관계명 구분 문자 '{relation_sep}'가 두 번 이상 나옴 ('{text}')")

    if ref_sep not in s:
        raise FkFormatError(f"'부모테이블{ref_sep}부모컬럼' 형식이 아님 ('{text}')")
    table, _, column = s.rpartition(ref_sep)
    table, column = table.strip(), column.strip()
    if not table or not column:
        raise FkFormatError(f"부모 테이블 또는 부모 컬럼이 비어 있음 ('{text}')")
    if ref_sep in table:
        raise FkFormatError(f"부모 테이블 이름에 '{ref_sep}'가 포함됨 - 스키마 접두는 지원하지 않음 ('{text}')")
    # 이름 길이: MS SQL 식별자 한계(128자). MySQL(64자)은 더 짧지만 문서는 엔진 공통이라 큰 쪽 기준으로 막는다.
    # 정상적인 이름이면 전체가 4000자를 넘을 수 없으므로, 넘는 것은 셀에 긴 문장을 잘못 붙여넣은 경우다
    # (MS SQL Extended Property 값은 nvarchar 4000자까지라, 도구가 미리 막지 않으면 서버 쪽에서 오류가 난다).
    for label, part in (("관계명", relation), ("부모 테이블", table), ("부모 컬럼", column)):
        if part is not None and len(part) > FK_NAME_MAX_CHARS:
            raise FkFormatError(f"{label}이(가) 너무 김 ({len(part)}자 > {FK_NAME_MAX_CHARS}자) - 이름이 아닌 문장을 붙여넣은 것은 아닌지 확인 ('{text[:40]}...')")
    total = len((relation + relation_sep if relation else "") + table + ref_sep + column)
    if total > MSSQL_EXT_PROP_MAX_CHARS:
        raise FkFormatError(f"FK 값 전체가 너무 김 ({total}자 > {MSSQL_EXT_PROP_MAX_CHARS}자)")
    return FkRef(relation, table, column)


def _multi_sep(settings):
    """settings(get_fk_settings 결과 또는 손으로 만든 딕셔너리)에서 여러 참조 구분 문자를 꺼낸다. 없으면 기본값(하위 호환)."""
    return settings.get("multi_sep") or FK_DEFAULTS["multi_sep"]


def split_fk_cell(text, multi_sep=","):
    """FK 칸 문자열을 참조 조각 목록으로 나눈다(앞뒤 공백 제거). 빈 칸이면 []. 문자열이 아니면 그대로 한 조각으로 돌려줘서 parse_fk_cell이 거부하게 한다."""
    if text is None:
        return []
    if not isinstance(text, str):
        return [text]
    if not text.strip():
        return []
    return [p.strip() for p in text.split(multi_sep)]


def parse_fk_cell_multi(text, relation_sep=":", ref_sep=".", multi_sep=","):
    """
    엑셀 FK 칸 -> [FkRef, ...]. 한 칸에 참조를 여러 개 넣을 수 있다(구분: multi_sep, 기본 ','): 'a.x, b.y'.
    한 컬럼이 여러 부모 테이블을 가리킬 수 있는 구조(예: main/main_live, 종류별 테이블)를 위한 것이다.
    - 각 조각은 parse_fk_cell과 같은 규칙(관계명은 선택)이다. 참조가 하나인 칸은 이전과 완전히 같은 결과다.
    - 빈 조각('a.x,,b.y', 끝의 쉼표), 같은 참조의 중복은 오류다(오타를 조용히 넘기지 않기 위해).
    빈 칸이면 []. 규칙에 안 맞으면 FkFormatError.
    """
    parts = split_fk_cell(text, multi_sep)
    if len(parts) <= 1:
        ref = parse_fk_cell(parts[0] if parts else text, relation_sep, ref_sep)
        return [ref] if ref else []
    refs, seen = [], set()
    for i, part in enumerate(parts, 1):
        if not part:
            raise FkFormatError(f"참조 {len(parts)}개 중 {i}번째가 비어 있음 - 쉼표가 연속되었거나 끝에 남아 있는지 확인 ('{text}')")
        ref = parse_fk_cell(part, relation_sep, ref_sep)
        key = (str(ref.relation or "").casefold(), ref.parent_table.casefold(), ref.parent_column.casefold())
        if key in seen:
            raise FkFormatError(f"같은 참조가 두 번 나옴: '{part}' ('{text[:80]}')")
        seen.add(key)
        refs.append(ref)
    total = len((multi_sep + " ").join(format_fk_ref(r, relation_sep, ref_sep) for r in refs))   # 저장되는 정규형과 같은 방식으로 이은 길이
    if total > MSSQL_EXT_PROP_MAX_CHARS:
        raise FkFormatError(f"FK 값 전체가 너무 김 ({total}자 > {MSSQL_EXT_PROP_MAX_CHARS}자, 참조 {len(refs)}개)")
    return refs


def format_fk_ref(ref, relation_sep=":", ref_sep="."):
    """FkRef -> 표준 표기 문자열 (저장/스냅샷 비교용 정규형)."""
    base = f"{ref.parent_table}{ref_sep}{ref.parent_column}"
    return f"{ref.relation}{relation_sep}{base}" if ref.relation else base


def normalize_fk_cell(text, relation_sep=":", ref_sep=".", multi_sep=","):
    """FK 칸 문자열 -> 정규형 문자열 (빈 칸이면 ""). 공백 차이 같은 사소한 편집을 '변경'으로 오인하지 않게 한다.
    참조가 여러 개면 'a.x, b.y'처럼 구분 문자 뒤에 공백 한 칸을 둔 형태로 통일한다(참조가 하나면 이전과 같음)."""
    refs = parse_fk_cell_multi(text, relation_sep, ref_sep, multi_sep)
    return (multi_sep + " ").join(format_fk_ref(r, relation_sep, ref_sep) for r in refs)


def group_fk_relationships(entries, cell_ids=None):
    """
    entries: [(자식컬럼, FkRef), ...] (시트의 행 순서).
    cell_ids: (선택) entries와 같은 길이의 목록. 같은 값이면 '같은 칸에서 나온 참조'라는 뜻이다(칸 하나에 참조가 여러 개인 경우).
              같은 칸에서 나온 항목끼리는 같은 컬럼이 여러 번 나와도 오류가 아니다. 주지 않으면(기본) 같은 컬럼이 두 번 나오면 오류다(기존 동작).
    같은 관계명은 하나의 (복합) 관계로 묶고, 관계명이 없으면 칸 하나가 독립된 단일 관계가 된다.
    반환: (relationships, errors, warnings)
      relationships: [{"name": str|None, "parent_table": str, "pairs": [(자식컬럼, 부모컬럼), ...]}, ...]
    """
    relationships, by_key = [], {}
    errors, warnings = [], []
    seen_child = {}   # 컬럼(소문자) -> 그 컬럼이 처음 나온 칸 번호

    for idx, (child_col, ref) in enumerate(entries):
        ck = child_col.casefold()
        cell = cell_ids[idx] if cell_ids is not None else idx   # cell_ids가 없으면 항목마다 다른 칸으로 본다(기존 동작)
        if ck in seen_child and seen_child[ck] != cell:
            errors.append(f"{child_col}: 같은 컬럼이 FK 목록에 두 번 나옴")
            continue
        seen_child.setdefault(ck, cell)

        if ref.relation is None:
            relationships.append({"name": None, "parent_table": ref.parent_table,
                                  "pairs": [(child_col, ref.parent_column)]})
            continue

        key = ref.relation.casefold()
        rel = by_key.get(key)
        if rel is None:
            rel = {"name": ref.relation, "parent_table": ref.parent_table, "pairs": []}
            by_key[key] = rel
            relationships.append(rel)
        else:
            if rel["name"] != ref.relation:
                warnings.append(f"관계명 대소문자가 다름: '{rel['name']}' / '{ref.relation}' (같은 관계로 묶음)")
            if rel["parent_table"].casefold() != ref.parent_table.casefold():
                errors.append(f"{child_col}: 관계 '{rel['name']}'가 서로 다른 부모 테이블을 참조함 "
                              f"('{rel['parent_table']}' / '{ref.parent_table}')")
                continue
        if any(pc.casefold() == ref.parent_column.casefold() for _, pc in rel["pairs"]):
            errors.append(f"{child_col}: 관계 '{rel['name']}'에서 부모 컬럼 '{ref.parent_column}'이(가) 중복됨")
            continue
        if any(cc.casefold() == ck for cc, _ in rel["pairs"]):
            errors.append(f"{child_col}: 관계 '{rel['name']}'에 같은 자식 컬럼이 두 번 들어감 - 한 칸의 여러 참조는 서로 다른 관계명을 쓰거나 관계명 없이 적으세요")
            continue
        rel["pairs"].append((child_col, ref.parent_column))

    return relationships, errors, warnings


def validate_fk_relationships(child_table, relationships, known_tables=None):
    """
    known_tables({테이블명: {컬럼명, ...}})가 주어지면 부모/자식의 존재 여부를 경고한다 (대소문자 무시).
    주어지지 않으면 확인할 근거가 없으므로 경고 없음. 반환: [경고 문자열, ...]
    """
    if not known_tables:
        return []
    lookup = {}
    for t, cols in known_tables.items():  # 대소문자만 다른 테이블이 둘 다 있어도(MySQL/Linux) 서로 덮어쓰지 않고 합친다
        lookup.setdefault(t.casefold(), set()).update(c.casefold() for c in cols)
    child_cols = lookup.get(child_table.casefold())
    warnings = []

    for rel in relationships:
        label = f"관계 '{rel['name']}'" if rel["name"] else f"컬럼 '{rel['pairs'][0][0]}'"
        parent_cols = lookup.get(rel["parent_table"].casefold())
        if parent_cols is None:
            warnings.append(f"{child_table} {label}: 부모 테이블 '{rel['parent_table']}'을(를) 찾을 수 없음")
        for child_col, parent_col in rel["pairs"]:
            if parent_cols is not None and parent_col.casefold() not in parent_cols:
                warnings.append(f"{child_table} {label}: 부모 컬럼 '{rel['parent_table']}.{parent_col}'을(를) 찾을 수 없음")
            if child_cols is not None and child_col.casefold() not in child_cols:
                warnings.append(f"{child_table} {label}: 자식 컬럼 '{child_col}'이(가) 테이블에 없음")
    return warnings


def analyze_table_fks(child_table, rows, settings, known_tables=None):
    """
    한 테이블의 FK 칸 전체를 분석한다.
    rows: [(자식컬럼, FK 칸 문자열), ...] / settings: get_fk_settings()의 첫 번째 반환값
    반환: {"relationships": [...], "errors": [...], "warnings": [...]}
    errors가 있으면 그 항목은 저장 대상으로 쓰면 안 된다.
    """
    entries, cell_ids, errors = [], [], []
    for n_row, (child_col, cell) in enumerate(rows):
        try:
            refs = parse_fk_cell_multi(cell, settings["relation_sep"], settings["ref_sep"], _multi_sep(settings))
        except FkFormatError as e:
            errors.append(f"{child_table}.{child_col}: {e}")
            continue
        for ref in refs:   # 한 칸에 참조가 여러 개면 같은 컬럼의 항목이 여러 개가 되고, 같은 칸 번호(행 순번)를 붙여 구분한다
            entries.append((child_col, ref))
            cell_ids.append(n_row)

    relationships, g_errors, g_warnings = group_fk_relationships(entries, cell_ids)
    errors += [f"{child_table}.{m}" for m in g_errors]
    warnings = [f"{child_table}: {m}" for m in g_warnings]
    warnings += validate_fk_relationships(child_table, relationships, known_tables)
    return {"relationships": relationships, "errors": errors, "warnings": warnings}


def _fk_cell_has_value(cell):
    return cell is not None and str(cell).strip() != ""


def fill_fk_cells(fields, stored_fks, settings):
    """
    DB에 저장된 FK(컬럼 -> 문자열)를 문서의 FK 칸(fields의 fk)에 채운다. 설명과 별개로 처리한다.
    - 컬럼 이름은 대소문자를 구분하지 않고 맞춘다(MySQL/MS SQL 컬럼 이름 규칙). 칸에 쓰는 값은 저장된 값 그대로다.
    - 지금의 FK 칸 파서가 거부하는 값(수작업으로 넣은 깨진 값 등)은 채우지 않는다. 그대로 채우면 그 문서를 다시 반영할 때
      FK 오류가 나기 때문이다. 거부된 항목은 problems에 (컬럼, 값, 사유)로 담는다.
    - 문서에 없는 컬럼(이미 사라졌거나 이름이 바뀐 컬럼)의 FK는 stale에 (컬럼, 값)으로 담는다 (버리지 않고 건수를 알리기 위함).
    반환: {"filled": 채운 칸 수, "problems": [...], "stale": [...]}
    """
    result = {"filled": 0, "problems": [], "stale": []}
    if not isinstance(stored_fks, dict) or not stored_fks:
        return result
    by_lower = {}
    for f in fields:
        by_lower.setdefault(str(f["field_id"]).casefold(), []).append(f)
    for col, value in stored_fks.items():
        targets = by_lower.get(str(col).casefold())
        if not targets:
            result["stale"].append((col, value))
            continue
        if not isinstance(value, str) or not value.strip():
            result["problems"].append((col, value, "문자열이 아니거나 비어 있음"))
            continue
        try:
            normalize_fk_cell(value, settings["relation_sep"], settings["ref_sep"], _multi_sep(settings))
        except FkFormatError as e:
            result["problems"].append((col, value, str(e)))
            continue
        for f in targets:
            f["fk"] = value.strip()
            f["fk_snapshot"] = f["fk"]   # 문서를 뽑은 시점의 값(숨김 스냅샷 열에 기록됨)
        result["filled"] += 1
    return result


def report_fk_fill(catalog, desc_map, fk_stats, seen_tables, live_table_names, max_lines=10):
    """
    추출 시 저장된 FK를 FK 칸에 채운 결과를 화면에 요약한다. 저장된 FK가 하나도 없으면 아무것도 출력하지 않는다
    (FK를 쓰지 않는 사용자에게는 변화가 없다).
    - 채움: 문서의 FK 칸에 채운 건수
    - 문제: 저장된 값이 지금의 FK 칸 형식과 맞지 않아 채우지 못한 것(그대로 채우면 다시 반영할 때 오류가 되기 때문)
    - 이번에 안 본 것: 저장된 FK 중 이번 실행의 테이블 패턴에 걸리지 않아 문서에 나오지 않은 테이블의 FK. 삭제 제안이 아니라 단순 안내다.
    - 사라진 것: 실제 DB에 없는 테이블/컬럼의 FK. 이 단계에서는 건드리지 않고 건수만 알린다(정리는 별도 단계).
    """
    fk_tables = {name for (otype, name) in desc_map if otype == META_TYPE_FK}
    if not fk_tables and not fk_stats["problems"]:
        return
    live = set(live_table_names)
    not_seen = sorted(t for t in fk_tables if t in live and t not in seen_tables)
    gone = sorted(t for t in fk_tables if t not in live)
    stale_cols = fk_stats["stale"]
    print(f"  [FK] 저장된 FK {len(fk_tables)}개 테이블 중 FK 칸에 채운 것: {fk_stats['filled']}건")
    if not_seen:
        print(f"       이번 실행의 테이블 패턴에 걸리지 않아 문서에 나오지 않은 테이블의 FK: {len(not_seen)}개 테이블 (삭제 대상 아님)")
    if gone or stale_cols:
        parts = []
        if gone:
            parts.append(f"DB에 없는 테이블 {len(gone)}개")
        if stale_cols:
            parts.append(f"DB에 없는 컬럼 {len(stale_cols)}건")
        print(f"       사라진 대상의 FK: {', '.join(parts)} - 이번에는 건드리지 않고 문서에도 나타나지 않음")
    for table, col, value, why in fk_stats["problems"][:max_lines]:
        print(f"  [경고] {table}.{col}: 저장된 FK 값을 칸에 채우지 않음 ({why}) 값={str(value)[:40]!r}")
    if len(fk_stats["problems"]) > max_lines:
        print(f"  ... 외 {len(fk_stats['problems']) - max_lines}건")


# MS SQL: 카탈로그의 (테이블, 컬럼) 목록을 한 번에 읽는 쿼리. 저장된 FK의 부모 테이블/컬럼이 실제로 있는지 확인하는 용도(읽기 전용).
# 점검 스크립트(make_mssql_smoke.py)가 이 상수를 그대로 서버에서 실행해 확인한다.
MSSQL_TABLE_COLUMNS_SQL = """
    SELECT t.name AS table_name, c.name AS column_name
    FROM sys.objects t
    JOIN sys.columns c ON c.object_id = t.object_id
    WHERE t.type IN ('U', 'V')
"""


def check_fk_references(entries, columns_by_table, settings):
    """
    저장된 FK가 가리키는 부모 테이블/컬럼이 같은 카탈로그에 실제로 있는지 확인한다 (읽기 전용 판정, 경고만).
    entries: [(자식 테이블, 자식 컬럼, 저장된 FK 값)]  /  columns_by_table: {테이블 이름: set(컬럼 이름)} (이름 비교는 대소문자 무시)
    - 부모가 같은 카탈로그에 없을 수 있는 정상적인 경우(다른 카탈로그, 아직 만들기 전)가 있어서 오류가 아니라 경고다.
    - 값이 지금의 형식에 안 맞으면 확인하지 않는다(그건 FK 칸을 채울 때 이미 걸러진다).
    반환: [경고 문자열]
    """
    lower_tables = {str(t).casefold(): {str(c).casefold() for c in cols} for t, cols in columns_by_table.items()}
    warnings = []
    for child_table, child_col, value in entries:
        try:
            refs = parse_fk_cell_multi(value, settings["relation_sep"], settings["ref_sep"], _multi_sep(settings))
        except FkFormatError:
            continue
        for ref in refs:   # 한 값에 참조가 여러 개이면 참조마다 따로 확인한다
            cols = lower_tables.get(ref.parent_table.casefold())
            if cols is None:
                warnings.append(f"{child_table}.{child_col} -> '{ref.parent_table}.{ref.parent_column}': 부모 테이블/뷰가 이번 실행의 카탈로그 어디에도 없음")
            elif ref.parent_column.casefold() not in cols:
                warnings.append(f"{child_table}.{child_col} -> '{ref.parent_table}.{ref.parent_column}': 부모 테이블/뷰에 그 컬럼이 없음")
    return warnings


def run_deferred_fk_reference_checks(pending, columns_by_catalog, settings):
    """
    추출(2번 메뉴)의 부모 확인을 '이번 실행의 모든 카탈로그'를 읽은 뒤 한꺼번에 한다.
    한 카탈로그만 보면 다른 카탈로그의 테이블이나 뷰를 부모로 가리키는 정상적인 FK가 경고로 나오기 때문이다(반영 쪽의 엑셀 전체 기준과 같은 기준).
    pending: [(카탈로그, [(자식 테이블/뷰, 자식 컬럼, 채운 FK 값), ...]), ...]
    columns_by_catalog: {카탈로그: {테이블 또는 뷰 이름: set(컬럼 이름)}}
    같은 이름이 여러 카탈로그에 있으면 그 FK가 속한 카탈로그의 것이 우선한다. 엑셀(이번 실행) 어디에도 없는 부모만 경고한다.
    """
    for catalog, entries in pending:
        if not entries:
            continue
        merged = {}
        for other, cols_map in columns_by_catalog.items():
            if other != catalog:
                for name, cols in cols_map.items():
                    merged.setdefault(name, set()).update(cols)
        for name, cols in columns_by_catalog.get(catalog, {}).items():   # 같은 카탈로그가 우선
            merged[name] = set(cols)
        report_fk_reference_warnings(catalog, check_fk_references(entries, merged, settings))


def report_fk_reference_warnings(catalog, warnings, max_lines=10):
    """참조 대상 확인 경고를 화면에 요약하고, 있으면 fk_log_file에도 남긴다. 경고가 없으면 아무것도 출력하지 않는다."""
    if not warnings:
        return
    print(f"  [FK 참조 확인] 저장된 FK 중 부모 테이블/뷰/컬럼을 이번 실행의 모든 카탈로그에서 찾지 못한 것 {len(warnings)}건 (이름이 바뀌었거나 이번 실행에 없는 객체일 수 있음, 경고만)")
    for w in warnings[:max_lines]:
        print(f"       [경고] {sql_comment(w)}")
    if len(warnings) > max_lines:
        print(f"       ... 외 {len(warnings) - max_lines}건 (전체는 {RUNTIME['fk_log_file']} 참고)")
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out = [f"===== {timestamp} - 추출 시 FK 참조 확인: {sql_comment(catalog)} =====", f"[요약] 부모 테이블/컬럼을 찾지 못한 FK {len(warnings)}건"]
    out += [f"[경고] {sql_comment(w)}" for w in warnings] + [""]
    with open(resolve_path(RUNTIME["fk_log_file"]), "a", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"       -> {RUNTIME['fk_log_file']}에도 기록됨")


def report_fk_fill_mssql(catalog, catalog_fks, fk_stats, filled_tables, table_object_ids, max_lines=10):
    """
    MS SQL 추출에서 저장된 FK를 FK 칸에 채운 결과를 요약한다. 카탈로그에 저장된 FK가 하나도 없으면 아무것도 출력하지 않는다
    (FK를 쓰지 않는 사용자에게는 변화가 없다).
    - 채움: 문서의 FK 칸에 채운 건수 / 깨진 값 경고(그대로 채우면 다시 반영할 때 FK 오류가 되므로 채우지 않음)
    - 이번 실행의 대상 테이블이 아닌 객체(테이블 패턴에 걸리지 않은 테이블, 뷰 등)에 저장된 FK는 건수만 알린다(삭제 대상 아님).
    MS SQL은 컬럼이 삭제되면 그 컬럼의 확장 속성도 함께 사라지므로, MySQL처럼 '사라진 컬럼의 FK'는 생기지 않는다.
    """
    if not catalog_fks:
        return
    others = [oid for oid in catalog_fks if oid not in table_object_ids]
    other_cols = sum(len(catalog_fks[oid]) for oid in others)
    print(f"  [FK] 저장된 FK가 있는 테이블 {len(filled_tables)}개에서 FK 칸에 채운 것: {fk_stats['filled']}건")
    if others:
        print(f"       이번 실행의 대상 테이블이 아닌 객체(테이블 패턴에 걸리지 않은 테이블, 뷰 등) {len(others)}개의 FK {other_cols}건은 문서에 나오지 않음 (삭제 대상 아님)")
    for table, col, value, why in fk_stats["problems"][:max_lines]:
        print(f"  [경고] {table}.{col}: 저장된 FK 값을 칸에 채우지 않음 ({why}) 값={str(value)[:40]!r}")
    if len(fk_stats["problems"]) > max_lines:
        print(f"  ... 외 {len(fk_stats['problems']) - max_lines}건")


def analyze_fk_deletions(rows, snapshot_rows, settings):
    """
    칸을 비운 FK(= 삭제 후보)를 찾는다. 판단 기준은 하나다: FK 칸은 지금 비어 있는데 같은 행의 스냅샷(문서를 뽑은 시점의 값)에는 값이 있는 컬럼.
    - 칸에 값이 있으면(같든 바뀌었든) 삭제 후보가 아니다(저장/갱신 대상).
    - 스냅샷이 없는 블록(옛 파일, 스냅샷 열 삭제)은 호출하지 않는다 -> 비어 있어도 아무것도 지우지 않는다.
    반환: {"deletions": {컬럼: 스냅샷 값}, "warnings": [...]}
    경고(막지는 않음): 복합 FK(같은 관계명 + 같은 부모 테이블에 컬럼이 둘 이상) 중 일부 컬럼만 비워서, 남은 컬럼이 더 작은 관계가 되는 경우.
    """
    cell_by_col = {col: cell for col, cell in rows}
    snap = {}
    warnings = []
    for col, v in snapshot_rows:
        if not _fk_cell_has_value(v):
            continue
        col = str(col)
        if col not in cell_by_col:
            continue   # 문서에서 그 컬럼의 행을 지운 것은 'FK를 지우라'는 뜻이 아니다(칸이 비어 있는 것과 다르다)
        try:
            # 스냅샷은 도구가 쓴 값이므로 지금의 FK 칸 형식 검사를 통과해야 한다. 아니면(숨김 열을 고친 경우 등) 그 값으로 삭제 SQL을 만들지 않는다.
            if not isinstance(v, str):
                raise FkFormatError("문자열이 아님")
            normalize_fk_cell(v, settings["relation_sep"], settings["ref_sep"], _multi_sep(settings))
        except FkFormatError:
            warnings.append(f"{col}: 숨김 스냅샷 값 {str(v)[:30]!r}이(가) FK 표기 형식에 맞지 않아 삭제 대상에서 뺌(숨김 열을 고치지 마세요)")
            continue
        snap[col] = str(v).strip()
    deletions = {col: v for col, v in snap.items() if not _fk_cell_has_value(cell_by_col.get(col))}
    if deletions:
        groups = {}
        for col, v in snap.items():
            try:
                refs = parse_fk_cell_multi(v, settings["relation_sep"], settings["ref_sep"], _multi_sep(settings))
            except FkFormatError:
                continue
            for ref in refs:
                if ref.relation:
                    groups.setdefault((ref.relation, ref.parent_table.casefold()), []).append(col)
        for (relation, _parent), cols in groups.items():
            gone = [c for c in cols if c in deletions]
            kept = [c for c in cols if c not in deletions]
            if len(cols) >= 2 and gone and kept:
                warnings.append(f"복합 FK '{relation}'의 일부 컬럼({', '.join(gone)})만 비워짐 - 남은 컬럼({', '.join(kept)})에는 같은 관계가 남아 "
                                f"더 작은 관계가 됨. 복합 FK를 지우려면 그 관계의 칸을 전부 비우세요")
    return {"deletions": deletions, "warnings": warnings}


def collect_fk_from_blocks(table_blocks, view_blocks, settings):
    """
    엑셀에서 읽은 블록들의 FK 칸을 테이블 단위로 분석한다 (DB에는 아무것도 하지 않는다).

    - FK 칸에 값이 하나도 없는 테이블은 결과에 넣지 않는다 (FK를 안 쓰는 사용자에게는 아무 일도 일어나지 않음).
    - 한 테이블에 오류가 하나라도 있으면 그 테이블의 FK는 통째로 제외한다 (relationships가 비고 excluded=True).
      복합 FK에서 한 칸만 틀렸는데 나머지만 반영하면 의미가 달라지기 때문이다.
    - FK 열 머리글이 'FK(제외)'인 블록('설명 없는 항목만' 문서)은 FK를 처리하지 않는다. 값이 적혀 있으면 참고 메시지만 남긴다.
    - 부모 테이블/컬럼이 엑셀 안에 없는 것은 오류가 아니라 경고다. 존재 확인은 엑셀 전체(같은 카탈로그 우선, 다른 카탈로그의 테이블, 뷰)를 기준으로 한다.
    - 같은 카탈로그에 같은 테이블 블록이 둘 이상이고 그 중 FK 값이 있으면(병합 파일 등) 어느 값이 맞는지 알 수 없어 오류다.
    - 뷰도 테이블과 똑같이 FK를 관리한다(뷰 컬럼의 FK 칸, 머리글 FK/FK(제외), 스냅샷, 삭제). 결과의 kind가 "VIEW"인 항목이 뷰다.

    settings: get_fk_settings()의 첫 번째 반환값.
    반환: {"tables": {(카탈로그, 테이블): {"relationships", "errors", "warnings", "cells", "excluded", "fk_cells"}},
           "notes": [...], "summary": {...}}
    """
    # 컬럼 목록(부모 존재 확인용)은 모든 블록에서 모으고, 중복 판정과 FK 처리는 FK 열 머리글이 'FK'인 블록만 대상으로 한다.
    # 뷰도 테이블처럼 FK를 관리한다: 뷰 블록을 같은 모양(table_name)으로 바꿔 한 목록으로 처리하고, 결과에 kind(TABLE/VIEW)만 남긴다.
    # (테이블과 뷰는 한 카탈로그 안에서 이름 공간을 같이 쓰므로 (카탈로그, 이름)이 겹치지 않는다.)
    all_blocks = list(table_blocks)
    for vb in (view_blocks or []):
        nb = dict(vb)
        nb["table_name"] = str(vb["view_name"])
        nb["_kind"] = "VIEW"
        all_blocks.append(nb)
    known, occurrences = {}, {}
    for b in all_blocks:
        cat, name = str(b.get("dbcat") or ""), str(b["table_name"])
        known.setdefault(cat, {})
        if b.get("_kind") != "VIEW":   # 부모 후보의 컬럼 목록: 테이블은 여기서, 뷰는 아래 view_known에서 따로 모은다
            known[cat].setdefault(name, set()).update(str(fid) for fid, _ in b["fields"])
        if b.get("fk_enabled", True):
            occurrences[(cat, name)] = occurrences.get((cat, name), 0) + 1
    # 부모 존재 확인의 기준은 '엑셀 전체'(실제 물리 구조에서 뽑은 문서)다: 다른 카탈로그의 테이블과 뷰도 있는 것으로 본다.
    # 같은 카탈로그의 것이 먼저고(같은 이름이 여러 곳에 있을 때), 없으면 다른 카탈로그의 테이블, 그다음 뷰에서 찾는다.
    # 엑셀 어디에도 없는 부모만 경고한다(이름 오타이거나 이 엑셀에 없는 테이블).
    view_known = {}
    for vb in (view_blocks or []):
        view_known.setdefault(str(vb["view_name"]), set()).update(str(f[0]) for f in vb.get("fields", []))
    known_for = {}
    for cat in known:
        merged = {}
        for other_cat, tabs in known.items():          # 다른 카탈로그의 테이블
            if other_cat != cat:
                for t, cols in tabs.items():
                    merged.setdefault(t, set()).update(cols)
        for t, cols in view_known.items():             # 뷰
            merged.setdefault(t, set()).update(cols)
        for t, cols in known[cat].items():             # 같은 카탈로그가 마지막에 덮어써서 우선한다
            merged[t] = set(cols)
        known_for[cat] = merged

    tables, notes, done = {}, [], set()
    for b in all_blocks:
        cat, name = str(b.get("dbcat") or ""), str(b["table_name"])
        key = (cat, name)
        rows = [(str(fid), cell) for fid, cell in b.get("fk_rows", [])]
        n_cells = sum(1 for _, cell in rows if _fk_cell_has_value(cell))

        if not b.get("fk_enabled", True):
            # '설명 없는 항목만' 문서(FK(제외))는 일부 컬럼만 들어 있어 FK를 확인하거나 지울 수 없다. 값이 적혀 있으면 알려만 준다.
            if n_cells:
                notes.append(f"{name}: FK 열 머리글이 '{FK_HEADER_DISABLED}'인 블록(설명 없는 항목만 문서)이라 FK 칸 값 {n_cells}건은 처리하지 않음")
            continue

        if occurrences[key] > 1:
            if key in done:
                if n_cells and key in tables:
                    tables[key]["fk_cells"] += n_cells
                continue
            done.add(key)
            same_key = [bb for bb in all_blocks if bb.get("fk_enabled", True) and (str(bb.get("dbcat") or ""), str(bb["table_name"])) == key]
            has_any_cell = any(_fk_cell_has_value(c) for bb in same_key for _, c in bb.get("fk_rows", []))
            has_any_snapshot = any(_fk_cell_has_value(v) for bb in same_key if bb.get("has_snapshot") for _, v in bb.get("snapshot_rows", []))
            if not has_any_cell and not has_any_snapshot:
                continue   # FK를 쓰지 않는 중복 블록은 조용히 무시(기존 동작). 스냅샷 값이 있으면 아래에서 오류로 알린다
            tables[key] = {"relationships": [], "warnings": [], "cells": {}, "excluded": True, "fk_cells": n_cells, "deletions": {},
                           "errors": [f"{name}: 같은 테이블 블록이 {occurrences[key]}번 나와서(병합 파일 등) 어느 FK 칸이 맞는지 알 수 없음 - 이 테이블의 FK는 읽지 않음"]}
            continue

        deletion = {"deletions": {}, "warnings": []}
        if b.get("has_snapshot"):
            deletion = analyze_fk_deletions(rows, b.get("snapshot_rows", []), settings)
        if n_cells == 0 and not deletion["deletions"]:
            for w in deletion["warnings"]:   # 삭제 후보가 없어도 스냅샷 이상 같은 경고는 버리지 않고 알린다
                notes.append(f"{name}: {w}")
            continue
        analysis = analyze_table_fks(name, rows, settings, known_for.get(cat)) if n_cells else {"relationships": [], "errors": [], "warnings": []}
        cells = {}
        for col, cell in rows:
            if not _fk_cell_has_value(cell):
                continue
            try:
                cells[col] = normalize_fk_cell(cell, settings["relation_sep"], settings["ref_sep"], _multi_sep(settings))
            except FkFormatError:
                cells[col] = str(cell).strip()
        errors = analysis["errors"]
        tables[key] = {"kind": b.get("_kind", "TABLE"), "relationships": [] if errors else analysis["relationships"], "errors": errors,
                       "warnings": analysis["warnings"] + deletion["warnings"], "cells": cells, "excluded": bool(errors), "fk_cells": n_cells,
                       # 오류가 있는 테이블은 삭제도 하지 않는다(통째로 제외)
                       "deletions": {} if errors else deletion["deletions"]}

    summary = {
        "tables_with_fk": len(tables),
        "fk_cells": sum(t["fk_cells"] for t in tables.values()),
        "relationships": sum(len(t["relationships"]) for t in tables.values()),
        "errors": sum(len(t["errors"]) for t in tables.values()),
        "warnings": sum(len(t["warnings"]) for t in tables.values()),
        "excluded_tables": sorted(f"{c}.{n}" if c else n for (c, n), t in tables.items() if t["excluded"]),
        "notes": len(notes),
        "deletions": sum(len(t.get("deletions", {})) for t in tables.values()),
    }
    return {"tables": tables, "notes": notes, "summary": summary}


def _fk_report_lines(result):
    """보고/로그에 쓸 (구분, 메시지) 목록. 줄바꿈은 한 줄로 정리한다."""
    lines = []
    for (cat, name), t in result["tables"].items():
        for m in t["errors"]:
            lines.append(("오류", sql_comment(m)))
        for col, snap in t.get("deletions", {}).items():   # 칸을 비워서 지워질 FK (되돌릴 수 없으므로 눈에 띄게, 이전 값과 함께)
            lines.append(("삭제", sql_comment(f"{name}.{col}: FK 칸을 비워서 삭제 대상 (이전 값: {snap})")))
        for m in t["warnings"]:
            lines.append(("경고", sql_comment(m)))
    for m in result["notes"]:
        lines.append(("참고", sql_comment(m)))
    # 오류 -> 삭제 -> 경고 -> 참고 순으로 보여준다 (콘솔은 줄 수를 제한하므로 중요한 오류/삭제가 잘리지 않게). 같은 종류 안에서는 원래 순서 유지.
    rank = {"오류": 0, "삭제": 1, "경고": 2, "참고": 3}
    return sorted(lines, key=lambda kv: rank[kv[0]])


def append_fk_log(input_file, result):
    """FK 칸 검사에서 오류/경고/참고가 있었을 때만 시각과 함께 fk_log_file에 누적 기록한다 (BOM 없는 UTF-8)."""
    lines = _fk_report_lines(result)
    if not lines:
        return False
    s = result["summary"]
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out = [f"===== {timestamp} - 입력: {sql_comment(input_file)} =====",
           f"[요약] FK 칸 {s['fk_cells']}건, 관계 {s['relationships']}개, 오류 {s['errors']}건, 경고 {s['warnings']}건, "
           f"참고 {s['notes']}건, 제외된 테이블 {len(s['excluded_tables'])}개, 삭제 대상 {s.get('deletions', 0)}건"]
    if s["excluded_tables"]:
        out.append("[제외된 테이블] " + ", ".join(s["excluded_tables"]))
    out += [f"[{kind}] {msg}" for kind, msg in lines]
    out.append("")
    with open(resolve_path(RUNTIME["fk_log_file"]), "a", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    return True


def report_fk_check(result, input_file, max_console_lines=15):
    """
    FK 칸 검사 결과를 화면에 요약하고, 문제가 있으면 로그 파일에도 남긴다.
    FK 칸에 값이 하나도 없고 참고할 것도 없으면 아무것도 출력하지 않는다.
    """
    s = result["summary"]
    if s["fk_cells"] == 0 and not result["notes"] and not s["errors"] and not s.get("deletions"):
        return
    lines = _fk_report_lines(result)
    if s["tables_with_fk"]:
        print(f"\n[FK 칸 검사] 테이블/뷰 {s['tables_with_fk']}개에서 FK 칸 {s['fk_cells']}건 확인 (관계 {s['relationships']}개 인식)"
              + ("" if lines else " - 오류/경고 없음"))
    else:
        print("\n[FK 칸 검사]")
    for kind, msg in lines[:max_console_lines]:
        print(f"  [{kind}] {msg}")
    if len(lines) > max_console_lines:
        print(f"  ... 외 {len(lines) - max_console_lines}건 (전체는 {RUNTIME['fk_log_file']} 참고)")
    if s["excluded_tables"]:
        print(f"  ※ 오류가 있는 테이블/뷰 {len(s['excluded_tables'])}개의 FK는 이번 반영에서 제외됩니다 "
              f"({', '.join(s['excluded_tables'][:5])}{' 외' if len(s['excluded_tables']) > 5 else ''}). 오류를 고친 뒤 다시 생성하세요.")
    if s.get("deletions"):
        print(f"  ※ FK 칸을 비운 {s['deletions']}건은 삭제 SQL이 만들어집니다(업무 테이블/뷰/설명은 건드리지 않고 FK 정보만). "
              f"문서를 뽑은 뒤 다른 사람이 FK를 바꿨다면 그 컬럼은 지워지지 않습니다. 의도하지 않았다면 칸을 다시 채우고 생성하세요.")
    if s["warnings"]:
        print("  ※ 경고는 반영을 막지 않습니다. 부모 테이블/뷰/컬럼이 이 엑셀(모든 카탈로그) 어디에도 없거나, 복합 FK의 일부만 비운 경우이니 확인하세요.")
    if append_fk_log(input_file, result):
        print(f"  -> {RUNTIME['fk_log_file']}에도 기록됨")


# =========================================================
# 메타데이터 전용 SQL 안전장치
#
# 이 도구가 만드는 SQL은 "설명/FK 메타데이터"만 다뤄야 하고, 실제 테이블/컬럼/프로시저/뷰의
# 구조를 바꾸는 구문이 섞이면 안 된다. 생성된 SQL 텍스트를 검사해서 허용 목록 밖의 구문이
# 하나라도 있으면 위반으로 보고한다 (생성 단계에서 파일로 쓰기 전에 호출하는 용도).
#
# 허용: MS SQL = USE/GO, IF EXISTS/ELSE/BEGIN/END, SELECT, EXEC sp_add/update/dropextendedproperty
#                (이름은 MS_Description 또는 FK 속성 이름만, drop은 FK 속성 이름만)
#       MySQL  = USE, Schema_Description 생성(CREATE TABLE IF NOT EXISTS), 그 테이블에 대한
#                INSERT / UPDATE / DELETE 만
# 문자열 리터럴, 주석, 따옴표로 감싼 식별자 안의 내용은 검사에서 제외한다
# (설명 본문에 'ALTER TABLE' 같은 글자가 있어도 오탐하지 않도록).
# =========================================================

class MetadataOnlyViolation(RuntimeError):
    """생성된 SQL에 메타데이터 외 구문이 섞여 있을 때."""


_ALLOWED_EXT_PROCS = ("sp_addextendedproperty", "sp_updateextendedproperty", "sp_dropextendedproperty")

# 설명 수정 스크립트(메뉴 1)가 쓰는 변수 선언/대입의 '정확한 형태'(문자열 리터럴은 안전장치 뼈대에서 ''로 단순화된 상태에서 비교).
# 변수 이름과 형식을 고정해서, 임의의 DECLARE/SET이 안전장치를 통과하는 일이 없게 한다.
_EDIT_NAME_VARS = "TABLENAME|COLUMNNAME|PROCEDURENAME|PARAMETERNAME|VIEWNAME|TYPENAME"
_EDIT_VAR_DECLARE_MSSQL = re.compile(rf"DECLARE @DESCRIPTIONVALUE NVARCHAR\(4000\)|DECLARE @(?:{_EDIT_NAME_VARS}) SYSNAME = N''")
_EDIT_VAR_SET_MSSQL = re.compile(r"SET @DESCRIPTIONVALUE = N''")
_EDIT_VAR_SET_MYSQL = re.compile(r"SET @DESCRIPTIONVALUE = ''")
_ALLOWED_FIRST_TOKENS = {
    "mssql": {"USE", "IF", "ELSE", "BEGIN", "END", "EXEC", "EXECUTE", "SELECT", "DECLARE", "SET"},   # DECLARE/SET은 아래에서 설명 수정 스크립트의 정확한 형태만 통과
    "mysql": {"SET", "USE", "INSERT", "UPDATE", "DELETE", "SELECT"},
}

_FORBIDDEN_SQL_PATTERNS = [
    (r"\bALTER\b", "ALTER 구문"),
    (r"\bFOREIGN\b", "FOREIGN KEY"),
    (r"\bCONSTRAINT\b", "CONSTRAINT"),
    (r"\bREFERENCES\b", "REFERENCES"),
    (r"\bDROP\b", "DROP 구문"),
    (r"\bTRUNCATE\b", "TRUNCATE"),
    (r"\bRENAME\b", "RENAME"),
    (r"\bSP_RENAME\b", "sp_rename"),
    (r"\b(?:GRANT|REVOKE|DENY)\b", "권한 변경"),
    (r"\bMERGE\b", "MERGE"),
    (r"\bREPLACE\s+INTO\b", "REPLACE INTO"),
    (r"\bCREATE\b", "허용되지 않은 CREATE"),
    (r"\bEXEC(?:UTE)?\s*\(", "동적 SQL"),
    (r"\bXP_\w+", "확장 프로시저"),
    (r"\b(?:OPENROWSET|OPENQUERY|OPENDATASOURCE)\b", "외부 데이터 접근"),
    (r"\b(?:KILL|SHUTDOWN|BACKUP|RESTORE|DBCC|WAITFOR|DECLARE)\b", "서버/세션 제어 구문"),
    (r"\bSET\s+(?:GLOBAL|PERSIST|PERSIST_ONLY|PASSWORD)\b", "서버 전역 설정/비밀번호 변경"),
    (r"@@(?:GLOBAL|PERSIST)", "서버 전역 변수"),
    (r"\bCALL\b", "CALL"),
    (r"\bLOAD\s+DATA\b", "LOAD DATA"),
    (r"\bINTO\s+(?:OUTFILE|DUMPFILE)\b", "파일 출력"),
]


def _scan_sql(sql, engine):
    """
    SQL 텍스트를 한 번 훑어서 검사용 뼈대(skeleton)를 만든다.
      - 주석은 제거한다. 단 MySQL의 '/*! ... */'(실행되는 주석)은 내용을 코드로 취급하고,
        MySQL의 '--'는 뒤에 공백이 있을 때만 주석으로 본다(공백이 없으면 코드).
      - 문자열 리터럴은 '§n§'(n = literals 인덱스)로 치환하고 원문은 literals에 따로 보관한다.
        -> 설명 본문에 'DROP TABLE'이나 'sp_addextendedproperty' 같은 글자가 있어도 구문으로 오인하지 않는다.
      - 따옴표/대괄호/백틱 식별자는 ' ID '로 치환한다.
    닫히지 않은 문자열 리터럴은 problems에 기록한다 (MySQL은 '\\'가 이스케이프라서 설명 끝의
    역슬래시가 닫는 따옴표를 먹는 경우를 잡아낸다).
    반환: (skeleton, literals, problems)
    """
    mysql = engine == "mysql"
    out, literals, problems = [], [], []
    quote_chars = ("'", '"') if mysql else ("'",)
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if c in quote_chars:
            j, closed = i + 1, False
            while j < n:
                if mysql and sql[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if sql[j] == c:
                    if j + 1 < n and sql[j + 1] == c:
                        j += 2
                        continue
                    closed = True
                    break
                j += 1
            if not closed:
                problems.append("닫히지 않은 문자열 리터럴이 있음 (역슬래시/따옴표 이스케이프 문제 가능)")
                literals.append(sql[i + 1:])
                out.append(f"'§{len(literals) - 1}§'")
                break
            literals.append(sql[i + 1:j])
            out.append(f"'§{len(literals) - 1}§'")
            i = j + 1
            continue
        if c == "-" and sql.startswith("--", i):
            if mysql and i + 2 < n and not sql[i + 2].isspace():
                out.append("--")
                i += 2
                continue
            j = sql.find("\n", i)
            i = n if j == -1 else j
            continue
        if c == "#" and mysql:
            j = sql.find("\n", i)
            i = n if j == -1 else j
            continue
        if c == "/" and sql.startswith("/*", i):
            if mysql and (sql.startswith("/*!", i) or sql.startswith("/*M!", i)):
                i += 3 if sql.startswith("/*!", i) else 4
                continue
            j = sql.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        if c in ("`", "[") or (c == '"' and not mysql):
            close = {"`": "`", "[": "]", '"': '"'}[c]
            j = sql.find(close, i + 1)
            # 식별자 안에서 닫는 글자를 두 번 쓰면 이스케이프다 (T-SQL의 ]] , MySQL의 `` , "" ). 이를 건너뛰고 진짜 끝을 찾는다.
            while j != -1 and j + 1 < n and sql[j + 1] == close:
                j = sql.find(close, j + 2)
            if j != -1:
                out.append(" ID ")
                i = j + 1
                continue
        out.append(c)
        i += 1
    return "".join(out), literals, problems


def _norm_sql(skeleton):
    """뼈대를 공백 정리 + 대문자화. 리터럴은 ''로 통일한 버전을 함께 돌려준다."""
    with_idx = re.sub(r"\s+", " ", skeleton).upper()
    return with_idx, re.sub(r"'§\d+§'", "''", with_idx)


def check_metadata_only_sql(sql_text, engine, fk_property_name=None):
    """
    생성된 SQL이 메타데이터 전용인지 검사한다.
    engine: "mssql" | "mysql". 반환: 위반 사유 문자열 리스트 (비어 있으면 통과).
    검사는 세 겹이다.
      1) 금지 구문 목록 (ALTER/DROP/FOREIGN KEY/... 어디에 나오든 차단)
      2) 각 문장의 첫 단어가 허용 목록에 있어야 함 (목록에 없는 새로운 위험 구문도 차단)
         + MySQL의 SET은 우리가 넣는 세션 머리말 2개와 정확히 같은 것만 허용
      3) INSERT/UPDATE/DELETE 대상은 Schema_Description만(UPDATE/DELETE는 WHERE 필수), EXEC 대상과 Extended Property 이름은 허용 목록만
    """
    fk_name = (fk_property_name or FK_DEFAULTS["property_name"]).lower()
    violations = []
    skeleton, literals, problems = _scan_sql(sql_text, engine)
    violations += problems

    norm_idx, norm = _norm_sql(skeleton)
    if engine == "mysql":
        # 우리가 만든 관리 테이블 DDL(한 가지 정확한 형태)과 UPSERT의 UPDATE는 허용
        ddl = re.sub(r"\s+", " ", schema_description_ddl(RUNTIME["mysql_meta_table"])).upper()
        norm_idx = norm_idx.replace(ddl, " ").replace("ON DUPLICATE KEY UPDATE", " ")
        norm = norm.replace(ddl, " ").replace("ON DUPLICATE KEY UPDATE", " ")

    norm_for_pieces = norm   # 문장 첫 단어/형태 검사(아래 2))는 선언을 걷어내기 전 문장으로 한다(선언의 정확한 형태를 거기서 검증)
    if engine == "mssql":
        # 설명 수정 스크립트(메뉴 1)의 변수 선언은 금지 패턴(DECLARE)에 걸리므로, '정확히 그 형태인 선언'만 금지 검사 전에 걷어낸다.
        # (정확한 형태가 아닌 DECLARE - 커서, 다른 변수 이름, 표현식 초기값 등 - 는 걷어내지 않아서 그대로 차단된다. 뒤의 2) 검사가 남은 DECLARE/SET도 한 번 더 막는다.)
        norm = re.sub(r"DECLARE @DESCRIPTIONVALUE NVARCHAR\(4000\)|DECLARE @(?:" + _EDIT_NAME_VARS + r") SYSNAME = N''", " ", norm)

    # 1) 금지 구문
    for pattern, label in _FORBIDDEN_SQL_PATTERNS:
        if re.search(pattern, norm):
            violations.append(f"허용되지 않은 구문: {label}")

    # 2) 문장 첫 단어 허용 목록
    allowed_sets = set()
    if engine == "mysql":
        for line in MYSQL_SESSION_PREAMBLE:
            sk, _, _ = _scan_sql(line, "mysql")
            allowed_sets.add(_norm_sql(sk)[1].strip().rstrip(";").strip())
    splitter = r";|\bGO\b" if engine == "mssql" else r";"
    for piece in re.split(splitter, norm_for_pieces):
        piece = piece.strip()
        if not piece:
            continue
        m = re.match(r"[A-Z_@#][A-Z0-9_@#]*", piece)
        first = m.group(0) if m else None
        if first not in _ALLOWED_FIRST_TOKENS[engine]:
            violations.append(f"허용되지 않은 문장 시작: {piece[:30]}")
        elif engine == "mysql" and first == "SET" and piece not in allowed_sets and not _EDIT_VAR_SET_MYSQL.fullmatch(piece):
            violations.append(f"허용되지 않은 SET 문: {piece[:40]}")
        elif engine == "mssql" and first in ("DECLARE", "SET") and not (_EDIT_VAR_DECLARE_MSSQL.fullmatch(piece) or _EDIT_VAR_SET_MSSQL.fullmatch(piece)):
            violations.append(f"허용되지 않은 {first} 문: {piece[:40]}")

    # 3) INSERT / UPDATE / DELETE 대상 제한
    for pattern in (r"\bINSERT\s+INTO\s+([A-Z0-9_\.]+)", r"\bUPDATE\s+([A-Z0-9_\.]+)", r"\bDELETE\s+FROM\s+([A-Z0-9_\.]+)"):
        for target in re.findall(pattern, norm):
            if engine != "mysql" or target != RUNTIME["mysql_meta_table"].upper():
                violations.append(f"관리 테이블({RUNTIME['mysql_meta_table']}) 이외 대상에 대한 데이터 변경: {target}")

    # 3) WHERE 없는 UPDATE/DELETE 금지: 관리 테이블의 행 전체를 한 번에 지우거나 바꾸는 문장(버그가 나도 설명/FK가 통째로 사라지지 않게)
    if engine == "mysql":
        for piece in re.split(r";", norm):
            piece = piece.strip()
            if re.match(r"(UPDATE\s+[A-Z0-9_\.]+|DELETE\s+FROM\s+[A-Z0-9_\.]+)\b", piece) and not re.search(r"\bWHERE\b", piece):
                violations.append(f"WHERE가 없는 UPDATE/DELETE는 허용되지 않음: {piece[:40]}")

    # 3) MS SQL: 줄 단독 GO는 클라이언트(SSMS/Azure Data Studio/sqlcmd)가 문자열이나 대괄호 식별자 '안'이어도 배치 구분자로 먼저 잘라 버린다.
    #    그러면 리터럴 한가운데서 SQL이 잘려 문법 오류가 나거나, 잘린 뒷부분이 코드로 해석된다(이 검사기는 리터럴을 정상적으로 닫힌 것으로 보므로 놓친다).
    #    그래서 원문에서 보이는 줄 단독 GO의 개수와, 리터럴/식별자를 걷어낸 뼈대에서 보이는 개수가 같아야 한다(다르면 일부가 리터럴/식별자 안에 있음).
    if engine == "mssql":
        go_line = re.compile(r"^[ \t]*GO[ \t]*$", re.I | re.M)
        norm_src = sql_text.replace("\r\n", "\n").replace("\r", "\n")
        norm_skel = skeleton.replace("\r\n", "\n").replace("\r", "\n")
        if len(go_line.findall(norm_src)) != len(go_line.findall(norm_skel)):
            violations.append("줄 단독 'GO'가 문자열 리터럴이나 식별자 안에 있음 (클라이언트가 그 줄에서 SQL을 잘라 버림). 설명/이름에 줄 단독 GO가 들어 있는지 확인하세요")

    # 3) EXEC 대상 제한 (MS SQL)
    exec_names = re.findall(r"\bEXEC(?:UTE)?\s+(@?[A-Z0-9_\.\[\]]+)", norm)
    if engine == "mysql" and exec_names:
        violations.append("MySQL SQL에 EXEC가 포함됨")
    for name in exec_names:
        last = name.split(".")[-1].strip("[]").lower()
        if last not in _ALLOWED_EXT_PROCS:
            violations.append(f"허용되지 않은 프로시저 실행: {name.lower()}")

    # 3) Extended Property 호출의 @name 제한.
    #    뼈대에서는 문자열 리터럴이 '§n§'로 치환돼 있어서, 설명 본문 속에 같은 글자가 있어도 호출로 세지 않는다.
    if engine == "mssql":
        call_pat = re.compile(r"\bsp_(add|update|drop)extendedproperty\b", re.I)
        named_pat = re.compile(r"\bsp_(add|update|drop)extendedproperty\s+@name\s*=\s*N?'§(\d+)§'", re.I)
        total_calls = len(call_pat.findall(skeleton))
        named_calls = named_pat.findall(skeleton)
        if total_calls != len(named_calls):
            violations.append("Extended Property 호출 중 @name을 첫 인자로 명시하지 않은 것이 있음")
        for action, idx in named_calls:
            prop = literals[int(idx)].replace("''", "'").lower()
            if action.lower() == "drop":
                if prop not in (fk_name, LOGICAL_PROPERTY_NAME.lower()):
                    violations.append(f"sp_dropextendedproperty는 FK 속성('{fk_name}')과 논리명 속성('{LOGICAL_PROPERTY_NAME.lower()}')만 대상으로 할 수 있음: '{prop}'")
            elif prop not in ("ms_description", fk_name, LOGICAL_PROPERTY_NAME.lower()):
                violations.append(f"허용되지 않은 Extended Property 이름: '{prop}'")

    seen, unique = set(), []
    for v in violations:
        if v not in seen:
            seen.add(v)
            unique.append(v)
    return unique


def assert_metadata_only_sql(sql_text, engine, fk_property_name=None):
    """검사에 실패하면 MetadataOnlyViolation을 던진다 (파일로 쓰기 전에 호출)."""
    violations = check_metadata_only_sql(sql_text, engine, fk_property_name)
    if violations:
        raise MetadataOnlyViolation("메타데이터 전용이 아닌 SQL이 감지됨: " + " / ".join(violations))


def write_sql_file_checked(path, sql_text, engine, fk_property_name=None):
    """
    생성한 SQL을 파일로 쓰기 전에 메타데이터 전용인지 검사한다.
    위반이 하나라도 있으면 파일을 만들지 않는다 (이미 같은 이름의 파일이 있어도 건드리지 않는다).
    반환: (성공 여부, 위반 사유 목록)
    """
    violations = check_metadata_only_sql(sql_text, engine, fk_property_name)
    if violations:
        return False, violations
    try:
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(sql_text)
    except Exception as e:
        hints = ["같은 이름의 파일이 다른 프로그램(편집기, SSMS 등)에서 열려 있거나 폴더에 쓰기 권한이 없음"] if isinstance(e, PermissionError) else []
        log_error("SQL 파일 쓰기 실패", exc=e, hints=hints, file=path)
        raise
    return True, []


def report_blocked_sql(out_name, out_path, violations):
    """안전장치로 파일 생성이 차단됐을 때의 안내를 출력한다."""
    print(f"  [차단] {out_name}: 메타데이터 전용이 아닌 SQL이 감지되어 파일을 만들지 않았습니다.")
    for v in violations:
        print(f"         - {v}")
    log_error("생성한 SQL이 안전장치(메타데이터 전용 검사)에 차단됨 - 파일을 만들지 않음", extra_lines=["위반 사유:"] + [f"  - {v}" for v in violations],
              file=out_path)
    if os.path.exists(out_path):
        print("         ※ 같은 이름의 기존 파일이 남아 있습니다. 이전 실행 결과이므로 사용하지 마세요.")


def collect_inputs():
    print("=== DB 테이블/프로시저/뷰 명세서 생성 ===")

    print("--- 생성 범위 선택 ---")
    print("  1: 전체 생성")
    print("  2: 설명 없는 항목만 생성 (테이블/컬럼/프로시저/파라미터 중 설명 미입력분, 테이블/컬럼은 논리명 미입력분 포함)")
    scope_choice = ask("선택", "1")
    missing_only = scope_choice.strip() == "2"

    # DB 종류의 기본값은 [spec_export] dbms. 엔진을 고른 뒤에 그 엔진([mssql]/[mysql]) 기준의 기본값을 읽는다.
    print("--- DB 종류 선택 ---")
    print("  1: MS SQL Server")
    print("  2: MySQL")
    default_engine_choice = "2" if load_config()["dbms"] == "mysql" else "1"
    engine_choice = ask("선택", default_engine_choice)
    engine = "mysql" if engine_choice.strip() == "2" else "mssql"

    config = load_config(engine=engine)
    apply_config(config)
    engine_label = "MySQL" if engine == "mysql" else "MS SQL Server"
    print(f"\n[config.ini 기본값 로딩됨 - {engine_label}]")
    # 표시 줄의 이름 칸 너비(콜론 앞에 공백 1칸이 남도록 가장 긴 키 길이 + 1): MySQL은 기준본과 같은 14칸, MS SQL은 table_type_include 기준 19칸
    w = 19 if engine == "mssql" else 14
    rows = [
        ("system_name", config["system_name"]),
        ("catalog", format_pattern_list(config["catalog"]) or "(없음 - 직접 입력 필요)"),
        ("table_include", format_pattern_list(config["table_include"]) or "(없음 - 전체 대상)"),
        ("table_exclude", format_pattern_list(config["table_exclude"]) or "(없음 - 제외 없음)"),
        ("proc_include", format_pattern_list(config["proc_include"]) or "(없음 - 전체 대상)"),
        ("proc_exclude", format_pattern_list(config["proc_exclude"]) or "(없음 - 제외 없음)"),
        ("view_include", format_pattern_list(config["view_include"]) or "(없음 - 전체 대상)"),
        ("view_exclude", format_pattern_list(config["view_exclude"]) or "(없음 - 제외 없음)"),
    ]
    if engine == "mssql":
        rows += [
            ("table_type_include", format_pattern_list(config["table_type_include"]) or "(없음 - 전체 대상)"),
            ("table_type_exclude", format_pattern_list(config["table_type_exclude"]) or "(없음 - 제외 없음)"),
        ]
    for key, value in rows:
        print(f"  {key:<{w}}: {value}")
    print()

    if engine == "mysql":
        inputs = collect_inputs_mysql(config)
    else:
        inputs = collect_inputs_mssql(config)

    inputs["missing_only"] = missing_only
    inputs["engine"] = engine
    return inputs


def collect_inputs_mysql(config):
    system_name = ask("System 이름 (예: Golfzon Live Service)", config["system_name"])
    host = ask("MySQL 서버 주소 (예: 127.0.0.1 또는 mysql.internal)")
    port_raw = ask("포트", "3306")
    try:
        port = int(port_raw)
    except ValueError:
        port = 3306

    catalog_default = format_pattern_list(config["catalog"])
    catalog_raw = ask("데이터베이스 이름 (콤마로 여러 개 가능)", catalog_default)
    catalogs = parse_patterns(catalog_raw)
    if not catalogs:
        report_error("데이터베이스는 최소 1개 이상 입력해야 합니다.", level="WARN")
        sys.exit(1)

    mysql_user = ask("MySQL 로그인 ID")
    mysql_password = ask_password("MySQL 로그인 비밀번호 (입력한 글자 수만큼 * 표시됨): ")

    print("\n--- 테이블 패턴 (콤마 구분, 엔터만 치면 위 기본값 사용) ---")
    table_include_patterns = parse_patterns(
        ask("테이블 포함 패턴 (예: tbl%)", format_pattern_list(config["table_include"]))
    )
    table_exclude_patterns = parse_patterns(
        ask("테이블 제외 패턴 (예: aa%)", format_pattern_list(config["table_exclude"]))
    )

    print("\n--- 프로시저 패턴 (콤마 구분, 엔터만 치면 위 기본값 사용) ---")
    proc_include_patterns = parse_patterns(
        ask("프로시저 포함 패턴 (예: sp_%)", format_pattern_list(config["proc_include"]))
    )
    proc_exclude_patterns = parse_patterns(
        ask("프로시저 제외 패턴 (예: wsp_%)", format_pattern_list(config["proc_exclude"]))
    )

    print("\n--- 뷰 패턴 (콤마 구분, 엔터만 치면 위 기본값 사용) ---")
    view_include_patterns = parse_patterns(
        ask("뷰 포함 패턴 (예: vw_%)", format_pattern_list(config["view_include"]))
    )
    view_exclude_patterns = parse_patterns(
        ask("뷰 제외 패턴", format_pattern_list(config["view_exclude"]))
    )

    return {
        "system_name": system_name,
        "host": host,
        "port": port,
        "catalogs": catalogs,
        "mysql_user": mysql_user,
        "mysql_password": mysql_password,
        "table_include_patterns": table_include_patterns,
        "table_exclude_patterns": table_exclude_patterns,
        "proc_include_patterns": proc_include_patterns,
        "proc_exclude_patterns": proc_exclude_patterns,
        "view_include_patterns": view_include_patterns,
        "view_exclude_patterns": view_exclude_patterns,
    }


def collect_inputs_mssql(config):
    system_name = ask("System 이름 (예: Golfzon Live Service)", config["system_name"])
    server = ask("SQL Server 주소 (예: MYSERVER\\INSTANCE 또는 IP,PORT)")

    catalog_default = format_pattern_list(config["catalog"])
    catalog_raw = ask("DB Catalog 이름 (콤마로 여러 개 가능, 예: GOLFZON_DB,V25_TOURNAMNT)", catalog_default)
    catalogs = parse_patterns(catalog_raw)
    if not catalogs:
        report_error("DB Catalog는 최소 1개 이상 입력해야 합니다.", level="WARN")
        sys.exit(1)

    print("\n--- 접속 방식 선택 ---")
    print("  1: AD 계정(Windows 통합인증)")
    print("  2: SQL Server 로그인 (ID/PW)")
    auth_choice = ask("선택", "1")

    sql_login = None
    sql_password = None
    if auth_choice.strip() == "2":
        sql_login = ask("SQL Server 로그인 ID")
        sql_password = ask_password("SQL Server 로그인 비밀번호 (입력한 글자 수만큼 * 표시됨): ")
        auth_type = "sql"
    else:
        auth_type = "ad"

    print("\n--- 테이블 패턴 (콤마 구분, 엔터만 치면 위 기본값 사용) ---")
    table_include_patterns = parse_patterns(
        ask("테이블 포함 패턴 (예: tbl%)", format_pattern_list(config["table_include"]))
    )
    table_exclude_patterns = parse_patterns(
        ask("테이블 제외 패턴 (예: aa%)", format_pattern_list(config["table_exclude"]))
    )

    print("\n--- 프로시저 패턴 (콤마 구분, 엔터만 치면 위 기본값 사용) ---")
    proc_include_patterns = parse_patterns(
        ask("프로시저 포함 패턴 (예: sp_%)", format_pattern_list(config["proc_include"]))
    )
    proc_exclude_patterns = parse_patterns(
        ask("프로시저 제외 패턴 (예: wsp_%)", format_pattern_list(config["proc_exclude"]))
    )

    print("\n--- 뷰 패턴 (콤마 구분, 엔터만 치면 위 기본값 사용) ---")
    view_include_patterns = parse_patterns(
        ask("뷰 포함 패턴 (예: vw_%)", format_pattern_list(config["view_include"]))
    )
    view_exclude_patterns = parse_patterns(
        ask("뷰 제외 패턴", format_pattern_list(config["view_exclude"]))
    )

    print("\n--- 사용자 지정 테이블 형식 패턴 (MS SQL 전용, 콤마 구분, 엔터만 치면 위 기본값 사용) ---")
    table_type_include_patterns = parse_patterns(
        ask("사용자 지정 테이블 형식 포함 패턴 (예: tt_%)", format_pattern_list(config["table_type_include"]))
    )
    table_type_exclude_patterns = parse_patterns(
        ask("사용자 지정 테이블 형식 제외 패턴", format_pattern_list(config["table_type_exclude"]))
    )

    return {
        "system_name": system_name,
        "server": server,
        "catalogs": catalogs,
        "auth_type": auth_type,
        "sql_login": sql_login,
        "sql_password": sql_password,
        "table_include_patterns": table_include_patterns,
        "table_exclude_patterns": table_exclude_patterns,
        "proc_include_patterns": proc_include_patterns,
        "proc_exclude_patterns": proc_exclude_patterns,
        "view_include_patterns": view_include_patterns,
        "view_exclude_patterns": view_exclude_patterns,
        "table_type_include_patterns": table_type_include_patterns,
        "table_type_exclude_patterns": table_type_exclude_patterns,
    }


# =========================================================
# 2. DB 연결 및 카탈로그 조회
# =========================================================

def pick_driver():
    """설치된 SQL Server ODBC 드라이버 중 가장 최신 버전을 자동 선택 (18 우선, 없으면 17)."""
    installed = pyodbc.drivers()
    for candidate in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"):
        if candidate in installed:
            return candidate
    # 후보가 전혀 없으면 이름에 'SQL Server'가 들어간 첫 드라이버로 폴백
    for d in installed:
        if "SQL Server" in d:
            return d
    raise RuntimeError(
        f"SQL Server ODBC 드라이버를 찾을 수 없습니다. 설치된 드라이버 목록: {installed}"
    )


def connect(server, database, auth_type="ad", sql_login=None, sql_password=None):
    register_secret(sql_password)
    host, port, instance = parse_server_address(server)
    driver, conn_str, started = None, None, time.time()
    try:
        driver = pick_driver()
        conn_str = (
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
        )
        if auth_type == "sql":
            conn_str += f"UID={sql_login};PWD={sql_password};"
        else:
            conn_str += "Trusted_Connection=yes;"
        # Driver 18은 기본적으로 암호화 연결을 강제하므로, 사내망 인증서 미구성 환경 대비 옵션 추가
        if "18" in driver:
            conn_str += "Encrypt=optional;"
        return pyodbc.connect(conn_str, timeout=CONNECT_TIMEOUT_SECONDS)
    except Exception as e:
        log_connection_failure("mssql", e, host, port=port, database=database, user=(sql_login if auth_type == "sql" else None),
                               auth=("SQL 로그인" if auth_type == "sql" else "Windows 통합 인증"), instance=instance, driver=driver,
                               conn_str=mask_secrets(conn_str) if conn_str else None, elapsed=time.time() - started)
        raise


def escape_like_literal(pattern):
    """
    사용자 입력 패턴에서 '%'는 와일드카드(임의 문자열)로 그대로 두고,
    '_'는 SQL LIKE의 와일드카드(임의 문자 1개)가 아닌 리터럴 문자로 취급되도록 이스케이프한다.
    예: 'sp_%'  -> 'sp[_]%'   (실제 'sp_'로 시작하는 이름만 매칭)
        '_%'    -> '[_]%'    (실제 '_'로 시작하는 이름만 매칭)
    '[' 자체가 패턴에 포함된 경우도 함께 이스케이프한다.
    '?'는 서버 비교 로직과 같이 "임의 문자 1개" 와일드카드로 쓰고, LIKE의 '_'로 바꿔 넣는다
    (리터럴 '_'를 먼저 이스케이프한 뒤에 바꾸므로 서로 섞이지 않는다).
      예: 'sp_?%' -> 'sp[_]_%'
    """
    return pattern.replace("[", "[[]").replace("_", "[_]").replace("?", "_")


def build_like_conditions(column, patterns, negate=False):
    """
    패턴 리스트 -> (조건문 문자열, 파라미터 리스트)
    negate=True 이면 NOT LIKE 로 묶어서 AND 연결, False 이면 LIKE 로 묶어서 OR 연결.
    """
    if not patterns:
        return "1=1", []
    op = "NOT LIKE" if negate else "LIKE"
    joiner = " AND " if negate else " OR "
    clauses = [f"{column} {op} ?" for _ in patterns]
    escaped_params = [escape_like_literal(p) for p in patterns]
    return "(" + joiner.join(clauses) + ")", escaped_params


def get_matching_views(cursor, include_patterns, exclude_patterns):
    inc_sql, inc_params = build_like_conditions("v.name", include_patterns, negate=False)
    exc_sql, exc_params = build_like_conditions("v.name", exclude_patterns, negate=True)

    sql = f"""
        SELECT v.object_id, v.name AS view_name,
               CAST(ep.value AS nvarchar(4000)) AS view_desc
        FROM sys.views v
        LEFT JOIN sys.extended_properties ep
            ON ep.major_id = v.object_id AND ep.minor_id = 0
           AND ep.name = 'MS_Description'
        WHERE {inc_sql} AND {exc_sql}
          AND v.is_ms_shipped = 0
        ORDER BY v.name
    """
    cursor.execute(sql, inc_params + exc_params)
    return [(row.object_id, row.view_name, row.view_desc) for row in cursor.fetchall()]


def get_matching_tables(cursor, include_patterns, exclude_patterns):
    inc_sql, inc_params = build_like_conditions("t.name", include_patterns, negate=False)
    exc_sql, exc_params = build_like_conditions("t.name", exclude_patterns, negate=True)

    sql = f"""
        SELECT t.object_id, t.name AS table_name,
               CAST(ep.value AS nvarchar(4000)) AS table_desc
        FROM sys.tables t
        LEFT JOIN sys.extended_properties ep
            ON ep.major_id = t.object_id AND ep.minor_id = 0
           AND ep.name = 'MS_Description'
        WHERE {inc_sql} AND {exc_sql}
          AND t.is_ms_shipped = 0
          AND t.name NOT IN ('sysdiagrams', 'dtproperties')
        ORDER BY t.name
    """
    cursor.execute(sql, inc_params + exc_params)
    return [(row.object_id, row.table_name, row.table_desc) for row in cursor.fetchall()]


def get_matching_procedures(cursor, include_patterns, exclude_patterns):
    inc_sql, inc_params = build_like_conditions("p.name", include_patterns, negate=False)
    exc_sql, exc_params = build_like_conditions("p.name", exclude_patterns, negate=True)

    sql = f"""
        SELECT p.object_id, p.name AS proc_name,
               CAST(ep.value AS nvarchar(4000)) AS proc_desc
        FROM sys.procedures p
        LEFT JOIN sys.extended_properties ep
            ON ep.major_id = p.object_id AND ep.minor_id = 0
           AND ep.name = 'MS_Description'
        WHERE {inc_sql} AND {exc_sql}
          AND p.is_ms_shipped = 0
        ORDER BY p.name
    """
    cursor.execute(sql, inc_params + exc_params)
    return [(row.object_id, row.proc_name, row.proc_desc) for row in cursor.fetchall()]


# MS SQL 사용자 지정 테이블 형식(User-Defined Table Type) 목록. 읽기 전용.
# sys.table_types: 형식 자체. type_table_object_id가 형식의 컬럼을 담은 내부 객체이며, 컬럼은 sys.columns로 읽는다.
# 형식 자체의 설명(MS_Description)은 확장 속성 class = 6(TYPE)에 major_id = user_type_id로 저장된다(SQL Server 2022 실서버 점검으로 확인됨).
MSSQL_TABLE_TYPES_SQL = """
    SELECT tt.user_type_id, tt.type_table_object_id, s.name AS schema_name, tt.name AS type_name,
           CAST(ep.value AS nvarchar(4000)) AS type_desc
    FROM sys.table_types tt
    JOIN sys.schemas s ON s.schema_id = tt.schema_id
    LEFT JOIN sys.extended_properties ep
        ON ep.class = 6 AND ep.major_id = tt.user_type_id AND ep.minor_id = 0 AND ep.name = 'MS_Description'
    WHERE tt.is_user_defined = 1 AND {inc_sql} AND {exc_sql}
    ORDER BY tt.name
"""


# 형식 컬럼의 설명은 확장 속성이 sys.extended_properties의 어느 class/major_id에 저장되는지에 의존하지 않고, 쓰기에 쓴 것과 같은
# 공식 함수(sys.fn_listextendedproperty, TYPE + COLUMN)로 읽는다. 컬럼마다 한 행(설명이 없으면 NULL). 읽기 전용이며 값은 ?로 바인딩한다.
# 인자 순서: 스키마 이름, 형식 이름, 형식의 내부 테이블 객체 id(type_table_object_id)
MSSQL_TABLE_TYPE_COLUMN_DESC_SQL = """
    SELECT c.name AS column_name, CAST(p.value AS nvarchar(4000)) AS column_desc
    FROM sys.columns c
    OUTER APPLY sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', ?, N'TYPE', ?, N'COLUMN', c.name) p
    WHERE c.object_id = ?
"""


def get_table_type_column_descs(cursor, schema_name, type_name, type_table_object_id):
    """사용자 지정 테이블 형식의 컬럼 설명을 읽는다(읽기 전용). 반환: {컬럼 이름: 설명}, 설명이 없는 컬럼은 포함하지 않음."""
    cursor.execute(MSSQL_TABLE_TYPE_COLUMN_DESC_SQL, [schema_name, type_name, type_table_object_id])
    return {row.column_name: row.column_desc for row in cursor.fetchall() if row.column_desc is not None}


def get_matching_table_types(cursor, include_patterns, exclude_patterns):
    """패턴에 맞는 사용자 지정 테이블 형식 목록. 반환: [(type_table_object_id, 스키마, 형식 이름, 형식 설명)]"""
    inc_sql, inc_params = build_like_conditions("tt.name", include_patterns, negate=False)
    exc_sql, exc_params = build_like_conditions("tt.name", exclude_patterns, negate=True)
    cursor.execute(MSSQL_TABLE_TYPES_SQL.format(inc_sql=inc_sql, exc_sql=exc_sql), inc_params + exc_params)
    return [(row.type_table_object_id, row.schema_name, row.type_name, row.type_desc) for row in cursor.fetchall()]


def get_table_columns(cursor, object_id):
    """
    반환: [{field_id, pk, null, type, length, default, fk, desc}, ...]
    fk는 여기서는 항상 None이다 (물리 FK를 읽지 않는다). 저장된 논리 FK는 호출한 쪽이 get_catalog_fks()로 읽어 채운다.
    """
    sql = """
        SELECT
            c.column_id,
            c.name AS column_name,
            ty.name AS type_name,
            c.max_length,
            c.precision,
            c.scale,
            c.is_nullable,
            dc.definition AS default_definition,
            CASE WHEN pk.column_id IS NOT NULL THEN 'PK' ELSE NULL END AS pk_flag,
            CAST(ep.value AS nvarchar(4000)) AS column_desc
        FROM sys.columns c
        JOIN sys.types ty ON c.user_type_id = ty.user_type_id
        LEFT JOIN sys.default_constraints dc
            ON dc.parent_object_id = c.object_id AND dc.parent_column_id = c.column_id
        LEFT JOIN (
            SELECT ic.object_id, ic.column_id
            FROM sys.index_columns ic
            JOIN sys.key_constraints kc
                ON kc.parent_object_id = ic.object_id
               AND kc.unique_index_id = ic.index_id
               AND kc.type = 'PK'
        ) pk ON pk.object_id = c.object_id AND pk.column_id = c.column_id
        LEFT JOIN sys.extended_properties ep
            ON ep.major_id = c.object_id AND ep.minor_id = c.column_id
           AND ep.name = 'MS_Description'
        WHERE c.object_id = ?
        ORDER BY c.column_id
    """
    cursor.execute(sql, [object_id])
    fields = []
    for row in cursor.fetchall():
        length = format_length(row.type_name, row.max_length, row.precision, row.scale)
        fields.append({
            "field_id": row.column_name,
            "pk": row.pk_flag,
            "null": "Y" if row.is_nullable else "NN",
            "type": row.type_name,
            "length": length,
            "default": strip_default_parens(row.default_definition),
            "fk": None,  # 물리 FK는 읽지 않는다. 논리 FK(확장 속성)는 get_catalog_fks()/fill_fk_cells()가 채운다
            "desc": row.column_desc,
        })
    return fields


# MS SQL: 컬럼의 확장 속성 중 FK 속성(config의 fk_property_name)을 카탈로그 전체에서 한 번에 읽는 쿼리.
# 읽기 전용(SELECT)이며, 속성 이름은 문자열로 끼워 넣지 않고 파라미터(?)로 바인딩한다.
# 점검 스크립트(make_mssql_smoke.py)가 이 상수를 그대로 가져가 서버에서 실행해 확인한다(도구가 실제로 보내는 쿼리를 검증하기 위해).
# ep.class = 1: 객체/컬럼, ep.minor_id > 0: 컬럼. 컬럼 정보(sys.columns)와 JOIN하므로 항상 실제 존재하는 컬럼만 나온다.
MSSQL_FK_READ_SQL = """
    SELECT ep.major_id AS object_id, c.name AS column_name, CAST(ep.value AS nvarchar(4000)) AS fk_value
    FROM sys.extended_properties ep
    JOIN sys.columns c ON c.object_id = ep.major_id AND c.column_id = ep.minor_id
    WHERE ep.class = 1 AND ep.minor_id > 0 AND ep.name = ?
    ORDER BY ep.major_id, c.column_id
"""


def get_catalog_fks(cursor, prop_name):
    """
    카탈로그 전체에서 FK 속성이 저장된 컬럼을 읽는다 (물리 FK가 아니라 확장 속성 문자열). 읽기 전용.
    반환: {object_id: {컬럼 이름: 저장된 값(문자열 또는 None)}}
    """
    cursor.execute(MSSQL_FK_READ_SQL, [prop_name])
    result = {}
    for row in cursor.fetchall():
        result.setdefault(row.object_id, {})[row.column_name] = row.fk_value
    return result


# MS SQL: 테이블과 컬럼의 논리명(Extended Property 'Logical_Name')을 카탈로그 전체에서 한 번에 읽는 쿼리. 읽기 전용(SELECT), 속성 이름은 파라미터(?)로 바인딩한다.
# minor_id = 0이 테이블, 그 밖은 컬럼(sys.columns와 JOIN하므로 실제 존재하는 컬럼만 나온다). 점검 스크립트(make_mssql_smoke.py)가 이 상수를 그대로 가져가 서버에서 실행해 확인한다.
MSSQL_LOGICAL_READ_SQL = """
    SELECT ep.major_id AS object_id, ep.minor_id AS minor_id, c.name AS column_name, CAST(ep.value AS nvarchar(4000)) AS logical_value
    FROM sys.extended_properties ep
    LEFT JOIN sys.columns c ON c.object_id = ep.major_id AND c.column_id = ep.minor_id
    WHERE ep.class = 1 AND ep.name = ? AND (ep.minor_id = 0 OR c.column_id IS NOT NULL)
    ORDER BY ep.major_id, ep.minor_id
"""


def get_catalog_logical_names(cursor, prop_name=LOGICAL_PROPERTY_NAME):
    """
    카탈로그 전체에서 논리명이 저장된 테이블/컬럼을 읽는다(읽기 전용).
    반환: {object_id: {"table": 테이블 논리명 또는 None, "columns": {컬럼 이름: 논리명}}}
    """
    cursor.execute(MSSQL_LOGICAL_READ_SQL, [prop_name])
    result = {}
    for row in cursor.fetchall():
        entry = result.setdefault(row.object_id, {"table": None, "columns": {}})
        if row.minor_id == 0:
            entry["table"] = row.logical_value
        else:
            entry["columns"][row.column_name] = row.logical_value
    return result


def build_view_summary(definition_text, referenced_objects):
    """
    뷰의 "구조 요약(참고용)" 텍스트를 조립한다.
    AI를 전혀 쓰지 않는 순수 규칙 기반 처리이며, 두 종류의 근거를 섞어 쓴다.
      1) referenced_objects: sys.sql_expression_dependencies로 얻은 실제 참조 테이블/뷰
         목록 (메타데이터 기반이라 정확함)
      2) definition_text: OBJECT_DEFINITION()으로 가져온 뷰 정의 텍스트에 대한
         키워드 매칭 (JOIN 종류/WHERE/GROUP BY/DISTINCT/집계함수 존재 여부) —
         이 부분은 완전한 SQL 파서가 아닌 휴리스틱이므로, 문자열 리터럴/주석 안에
         우연히 같은 단어가 있으면 오탐할 수 있다. 어디까지나 "참고용"이며
         DB에 저장되거나 정식 Description으로 취급되지 않는다.
    이 함수는 DB 연결 없이 텍스트만으로 동작하므로 단위 테스트가 쉽다.
    """
    lines = []

    if referenced_objects:
        lines.append("참조 테이블/뷰: " + ", ".join(referenced_objects))
    else:
        lines.append("참조 테이블/뷰: (확인 안 됨)")

    if not definition_text:
        lines.append("(정의 텍스트 비공개 - WITH ENCRYPTION 등)")
        return "\n".join(lines)

    text_upper = definition_text.upper()

    join_types = []
    for jt in ("LEFT JOIN", "RIGHT JOIN", "FULL JOIN", "INNER JOIN", "CROSS JOIN"):
        if jt in text_upper:
            join_types.append(jt)
    if join_types:
        lines.append("JOIN: " + ", ".join(join_types))

    flags = []
    if re.search(r"\bWHERE\b", text_upper):
        flags.append("WHERE 있음")
    if re.search(r"\bGROUP\s+BY\b", text_upper):
        flags.append("GROUP BY 있음")
    if re.search(r"\bDISTINCT\b", text_upper):
        flags.append("DISTINCT 있음")
    if re.search(r"\bUNION\b", text_upper):
        flags.append("UNION 있음")
    if flags:
        lines.append(" / ".join(flags))

    agg_funcs = []
    for fn in ("SUM", "COUNT", "AVG", "MAX", "MIN"):
        if re.search(rf"\b{fn}\s*\(", text_upper):
            agg_funcs.append(fn)
    if agg_funcs:
        lines.append("집계함수: " + ", ".join(agg_funcs))

    return "\n".join(lines)


def get_view_summary(cursor, object_id, schema=None):
    """
    뷰 하나에 대한 "구조 요약(참고용)"을 DB에서 조회해 조립한다.
    """
    schema = schema or RUNTIME["mssql_schema"]
    cursor.execute(
        """
        SELECT DISTINCT
            COALESCE(referenced_schema_name, ?) AS ref_schema,
            referenced_entity_name AS ref_name
        FROM sys.sql_expression_dependencies
        WHERE referencing_id = ?
          AND referenced_entity_name IS NOT NULL
        """,
        [schema, object_id],
    )
    referenced = sorted({
        f"{row.ref_schema}.{row.ref_name}" for row in cursor.fetchall()
    })

    cursor.execute("SELECT OBJECT_DEFINITION(?) AS def_text", [object_id])
    row = cursor.fetchone()
    definition_text = row.def_text if row else None

    return build_view_summary(definition_text, referenced)


def get_procedure_params(cursor, object_id):
    """
    반환: [{param_id, inout, null, type, length, default, desc}, ...]
    - 반환값(RETURN) 자체는 제외, 파라미터만 나열
    - Description은 sys.extended_properties(MS_Description)에 등록된 값이 있으면 가져오고,
      없으면 공란 (수기 입력용)
    """
    sql = """
        SELECT
            pr.parameter_id,
            pr.name AS param_name,
            ty.name AS type_name,
            pr.max_length,
            pr.precision,
            pr.scale,
            pr.is_output,
            pr.has_default_value,
            pr.default_value,
            CAST(ep.value AS nvarchar(4000)) AS param_desc
        FROM sys.parameters pr
        JOIN sys.types ty ON pr.user_type_id = ty.user_type_id
        LEFT JOIN sys.extended_properties ep
            ON ep.major_id = pr.object_id AND ep.minor_id = pr.parameter_id
           AND ep.name = 'MS_Description'
        WHERE pr.object_id = ? AND pr.parameter_id > 0
        ORDER BY pr.parameter_id
    """
    cursor.execute(sql, [object_id])
    params = []
    for row in cursor.fetchall():
        length = format_length(row.type_name, row.max_length, row.precision, row.scale)
        default_val = None
        if row.has_default_value and row.default_value is not None:
            default_val = str(row.default_value)
        params.append({
            "param_id": row.param_name,
            "inout": "OUT" if row.is_output else "IN",
            "null": None,  # SQL Server 파라미터는 NULL 허용 여부가 스키마 레벨에 없음(호출부 결정) -> 공란
            "type": row.type_name,
            "length": length,
            "default": default_val,
            "desc": row.param_desc,  # MS_Description 있으면 사용, 없으면 None(공란, 수기 입력)
        })
    return params


def strip_default_parens(value):
    """
    SQL Server는 DEFAULT 제약조건 정의를 괄호로 감싸서 저장한다 (예: ((0)), (getdate())).
    전체를 감싸는 괄호만 안전하게(중첩 포함) 벗겨내고 값만 남긴다.
    'a' 나 'b' 처럼 괄호로 시작 안 하는 값, 혹은 (a)+(b) 처럼 부분 괄호는 건드리지 않는다.
    """
    if value is None:
        return None
    v = value.strip()
    while v.startswith("(") and v.endswith(")"):
        depth = 0
        fully_wrapped = True
        for i, ch in enumerate(v):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i != len(v) - 1:
                    fully_wrapped = False
                    break
        if not fully_wrapped:
            break
        v = v[1:-1].strip()
    return v


def format_length(type_name, max_length, precision, scale):
    n_types = {"nvarchar", "nchar"}
    char_types = {"varchar", "char", "varbinary", "binary"}
    if max_length == -1:
        return "MAX"
    if type_name in n_types:
        return max_length // 2
    if type_name in char_types:
        return max_length
    if type_name in ("decimal", "numeric"):
        return f"{precision},{scale}"
    return None  # int, datetime 등 길이 표기 불필요 타입


# =========================================================
# 2-B. MySQL 연결 및 카탈로그 조회
#      MySQL은 뷰/프로시저 코멘트 기능이 아예 없거나(뷰) 위험하므로(컬럼 코멘트 변경 시
#      전체 컬럼 재정의 필요), 별도 관리 테이블 Schema_Description(JSON)에 저장한다.
#      실제 사용자 테이블/뷰/프로시저의 물리적 정의는 절대 건드리지 않는다.
# =========================================================

def schema_description_ddl(table_name):
    """
    MySQL 설명/FK/논리명 저장용 관리 테이블 DDL. 이름은 상수 MYSQL_META_TABLE(고정).
    문자셋(utf8mb4)을 명시하는 이유: 생략하면 그 DB의 기본 문자셋을 따라가는데, Aurora MySQL 5.7처럼 latin1이 기본인 DB에서는
    한글 테이블/컬럼 이름을 넣을 때 ERROR 1366으로 반영 스크립트가 중간에 멈춘다(일부만 반영됨).
    컬럼 길이는 utf8mb4 기준 컬럼당 512바이트라 5.7(COMPACT)의 컬럼 키 767바이트 제한 안에 들어간다.
    이미 만들어진 테이블은 CREATE TABLE IF NOT EXISTS 때문에 바뀌지 않는다.
    """
    return f"""CREATE TABLE IF NOT EXISTS {table_name} (
    db_name      VARCHAR(128) NOT NULL,
    object_type  VARCHAR(20)  NOT NULL,
    object_name  VARCHAR(128) NOT NULL,
    description  JSON NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (db_name, object_type, object_name)
) DEFAULT CHARSET=utf8mb4"""


# 기본 이름 기준 DDL (호환/테스트용). 실제 생성 SQL은 항상 schema_description_ddl(RUNTIME["mysql_meta_table"])를 쓴다.
SCHEMA_DESCRIPTION_DDL = schema_description_ddl(MYSQL_META_TABLE)


# ---------------------------------------------------------
# MySQL 관리 테이블에 저장되는 데이터의 형식 (object_type 값, description JSON의 키).
# 이미 저장된 데이터와 호환되어야 하므로 config가 아니라 상수로 한곳에 모아 둔다.
#   설명 행: object_type = TABLE | VIEW | PROCEDURE, object_name = 객체 이름
#     TABLE/VIEW : {"tbl_desc"|"view_desc": "...", "columns": {컬럼: 설명}}
#     PROCEDURE  : {"proc_desc": "...", "params": {파라미터: 설명}}
#   FK 행   : object_type = FK, object_name = 자식 테이블 이름 (테이블당 1행, 설명 행과는 별개)
#     {"fks": {자식 컬럼: "관계명:부모테이블.부모컬럼" 또는 "부모테이블.부모컬럼"}}
#     -> 물리 FK가 아니라 문자열일 뿐이다. MS SQL의 FK_Ref Extended Property 값과 같은 문자열을 쓴다.
# ---------------------------------------------------------
META_TYPE_TABLE = "TABLE"
META_TYPE_VIEW = "VIEW"
META_TYPE_PROCEDURE = "PROCEDURE"
META_TYPE_FK = "FK"
META_KEY_TABLE_DESC = "tbl_desc"
META_KEY_VIEW_DESC = "view_desc"
META_KEY_PROC_DESC = "proc_desc"
META_KEY_COLUMNS = "columns"
META_KEY_PARAMS = "params"
META_KEY_FKS = "fks"
META_KEY_LOGICAL_NAME = "logical_name"          # MySQL: TABLE 행 JSON의 테이블 논리명
META_KEY_LOGICAL_COLUMNS = "logical_columns"    # MySQL: TABLE 행 JSON의 컬럼 논리명 객체 {컬럼: 논리명}


def mysql_escape(text):
    """
    MySQL/MariaDB 문자열 리터럴용 이스케이프.
    MySQL은 문자열 안에서 '\\'가 이스케이프 문자라서 MS SQL 방식(작은따옴표만 두 번 쓰기)만으로는
    부족하다. 역슬래시를 먼저 두 번으로 만들고, 그다음 작은따옴표를 두 번으로 만든다.
      - 줄바꿈이 있는 설명: JSON 텍스트의 '\\n'(백슬래시+n) 표기가 SQL 단계에서 실제 줄바꿈으로
        풀려 JSON이 깨지던 문제를 막는다.
      - 'C:\\temp' 같은 설명: '\\t'가 탭으로, 모르는 이스케이프는 백슬래시가 사라지며 값이 바뀌던
        문제를 막는다.
      - 설명이 '\\'로 끝나는 경우: 닫는 따옴표를 먹어서 구문 오류가 나던 문제를 막는다.
      - 줄바꿈/CR/탭/NUL/Ctrl-Z: SQL 텍스트 안에 그대로 두면 mysql 클라이언트가 CRLF를 LF로
        바꾸는 등 값이 달라지고, 생성된 .sql을 에디터에서 열어 저장만 해도(줄바꿈 변환) 저장되는
        값이 조용히 바뀐다. 그래서 \\n \\r \\t \\0 \\Z 로 이스케이프해서 리터럴이 항상 한 줄이 되게 한다.
    """
    s = str(text).replace("\\", "\\\\").replace("'", "''")
    for ch, esc in (("\n", "\\n"), ("\r", "\\r"), ("\t", "\\t"), ("\x00", "\\0"), ("\x1a", "\\Z")):
        s = s.replace(ch, esc)
    return s


_UNSAFE_IDENT_CHARS = set("'\"\\;`\r\n\t\x00\x1a")


def mysql_ident(name):
    """
    USE `이름` 에 쓰는 MySQL 백틱 식별자. 이름에 따옴표(', "), 백슬래시, 세미콜론, 백틱, 줄바꿈/탭/제어 문자가 있으면 거부한다.
    백틱 식별자 안의 따옴표/백슬래시는 일부 클라이언트(예: Azure Data Studio)의 문장 분리기가 문자열의 시작/끝으로 오해해서
    그 뒤의 스크립트를 한 덩어리로 삼켜 버릴 수 있고(점검 스크립트에서 확인된 것과 같은 종류의 문제), 세미콜론은 문장 경계로 오해될 수 있다.
    DB 이름에 이런 글자가 들어가는 일은 실제로는 거의 없어서, 조용히 위험한 SQL을 만드는 대신 이유를 알리고 그 카탈로그는 만들지 않는다.
    """
    text = str(name)
    bad = sorted({ch for ch in text if ch in _UNSAFE_IDENT_CHARS or ord(ch) < 32})
    if not text.strip() or bad:
        shown = "".join(repr(ch)[1:-1] for ch in bad) or "(빈 이름)"
        raise UnsafeIdentifier(f"데이터베이스 이름 {text!r}에 안전하지 않은 글자({shown})가 있어 USE 문장을 만들 수 없음")
    return text


def mysql_str(value):
    r"""
    MySQL 문자열을 SQL 표현식으로 만든다. 보통은 리터럴 'xxx' (mysql_escape 적용).

    예외: 이스케이프한 리터럴 안에 '백슬래시 바로 뒤의 따옴표'가 생기는 값(값이 \로 끝나거나, \ 뒤에 ' 가 오는 경우)은
    CONVERT(0x... USING utf8mb4) 16진수 표현으로 내보낸다. 일부 클라이언트(예: Azure Data Studio)의 문장 분리기가
    '\\' 뒤의 따옴표를 문자열의 끝으로 보지 못하고 이스케이프된 따옴표로 읽어서, 그 뒤의 스크립트 전체를 한 덩어리로 삼켜
    버리는 것이 확인되었다(점검 스크립트가 17번째 문장에서 멈춤). 16진수 표현에는 백슬래시/따옴표가 아예 없어서 어떤
    클라이언트에서도, 서버의 NO_BACKSLASH_ESCAPES 설정과도 무관하게 안전하다. 그 밖의 값은 사람이 검토하기 쉽도록
    읽을 수 있는 리터럴을 그대로 쓴다.
    """
    body = mysql_escape(value)
    if "\\'" in body + "'":
        return "CONVERT(0x" + str(value).encode("utf-8").hex() + " USING utf8mb4)"
    return "'" + body + "'"


def mysql_json_patch(patch):
    """
    JSON_MERGE_PATCH(RFC 7396)에 줄 패치를 JSON_OBJECT(...) SQL 표현식으로 만든다.
      patch: {키: 문자열 | None | 중첩 dict}   (None = 그 키 삭제)
    키를 JSON 경로 표현식($.a."b")이 아니라 SQL 문자열 리터럴로 직접 주기 때문에, 컬럼/테이블 이름이 어떤 글자이든
    (역슬래시, '-'로 시작하는 이름 등) 경로 파싱 오류 없이 정확히 그 키로 저장/삭제된다.
    (예전의 JSON_SET/JSON_REMOVE 경로 방식은 '-a', '-1', 역슬래시가 든 이름에서 오류나 잘못된 키 저장이 있었다.)
    부분 병합이라서 패치에 없는 기존 키는 그대로 남고, 중간 키(columns, fks 등)가 없으면 알아서 만들어진다.
    필요 조건: JSON_MERGE_PATCH를 지원하는 서버. 공식 지원은 MySQL 5.7.22부터이지만, 사용자 환경의 Aurora MySQL(VERSION()=5.7.12)에서도
    동작하는 것을 확인했다(버전 번호가 아니라 함수 지원 여부가 기준). MySQL 8.0.39/8.0.42에서도 확인.
    """
    def expr(value):
        if value is None:
            return "NULL"
        if isinstance(value, dict):
            return "JSON_OBJECT(" + ", ".join(f"{mysql_str(k)}, {expr(v)}" for k, v in value.items()) + ")"
        return mysql_str(value)
    return expr(patch)


# 생성되는 모든 MySQL 스크립트의 맨 앞에 넣는 세션 설정.
#  - SET NAMES utf8mb4: 실행하는 mysql 클라이언트의 기본 문자셋(로케일에 따라 다름)과 무관하게
#    한글/이모지가 깨지지 않게 한다.
#  - sql_mode에서 NO_BACKSLASH_ESCAPES 제거: 서버가 이 모드로 떠 있으면 mysql_escape가 만든
#    '\\\\'가 역슬래시 2개로 저장되므로, 이 스크립트를 실행하는 세션에서만 해제해 결과를 항상 같게 한다.
# 둘 다 현재 접속 세션에만 적용되며 테이블/데이터/구조에는 영향이 없다.
MYSQL_SESSION_PREAMBLE = [
    "SET NAMES utf8mb4;",
    "SET SESSION sql_mode = REPLACE(@@SESSION.sql_mode, 'NO_BACKSLASH_ESCAPES', '');",
]


def connect_mysql(host, port, user, password, database):
    register_secret(password)
    started = time.time()
    try:
        return pymysql.connect(
            host=host, port=port, user=user, password=password,
            database=database, charset="utf8mb4", connect_timeout=CONNECT_TIMEOUT_SECONDS,
        )
    except Exception as e:
        log_connection_failure("mysql", e, host, port=port, database=database, user=user, auth="MySQL 계정(사용자/비밀번호)",
                               elapsed=time.time() - started)
        raise


def escape_like_literal_mysql(pattern):
    """
    MySQL LIKE는 '\\'가 기본 이스케이프 문자. '_'를 리터럴로 취급하도록 이스케이프하고,
    '?'는 "임의 문자 1개" 와일드카드('_')로 바꿔 넣는다 (MS SQL 쪽과 같은 규칙).
    """
    return pattern.replace("\\", "\\\\").replace("_", "\\_").replace("?", "_")


def build_like_conditions_mysql(column, patterns, negate=False):
    if not patterns:
        return "1=1", []
    op = "NOT LIKE" if negate else "LIKE"
    joiner = " AND " if negate else " OR "
    clauses = [f"{column} {op} %s" for _ in patterns]
    escaped_params = [escape_like_literal_mysql(p) for p in patterns]
    return "(" + joiner.join(clauses) + ")", escaped_params


def load_schema_descriptions_mysql(cursor, database):
    """
    Schema_Description에서 이 DB(db_name)의 모든 설명을 한번에 읽어와 파싱.
    테이블이 아직 없으면(최초 사용) 에러 없이 빈 dict 반환.
    반환: {(object_type, object_name): parsed_json_dict}
    """
    try:
        cursor.execute(
            f"SELECT object_type, object_name, description FROM {RUNTIME['mysql_meta_table']} WHERE db_name=%s",
            [database],
        )
        rows = cursor.fetchall()
    except Exception as e:
        # 관리 테이블이 아직 없는 것(MySQL 오류 1146, 최초 사용)은 정상이라 기록하지 않는다. 그 밖의 이유(권한, 접속 끊김 등)는 경고로 남긴다.
        if not (getattr(e, "args", None) and e.args and e.args[0] == 1146):
            log_warning(f"관리 테이블({RUNTIME['mysql_meta_table']})을 읽지 못해 저장된 설명 없이 진행함", exc=e, database=database)
        return {}
    result = {}
    for object_type, object_name, description_json in rows:
        try:
            parsed = description_json if isinstance(description_json, dict) else json.loads(description_json)
        except (TypeError, ValueError) as e:
            log_warning("관리 테이블의 JSON을 해석하지 못해 그 행은 건너뜀", exc=e, database=database, object_type=object_type, object_name=object_name)
            continue
        result[(object_type, object_name)] = parsed
    return result


def get_matching_tables_mysql(cursor, database, include_patterns, exclude_patterns):
    inc_sql, inc_params = build_like_conditions_mysql("TABLE_NAME", include_patterns, negate=False)
    exc_sql, exc_params = build_like_conditions_mysql("TABLE_NAME", exclude_patterns, negate=True)
    sql = f"""
        SELECT TABLE_NAME
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = %s
          AND TABLE_TYPE = 'BASE TABLE'
          AND TABLE_NAME <> %s
          AND {inc_sql} AND {exc_sql}
        ORDER BY TABLE_NAME
    """
    # 이 도구가 만든 관리 테이블(이름은 config)은 명세서 대상에서 항상 제외
    cursor.execute(sql, [database, RUNTIME["mysql_meta_table"]] + inc_params + exc_params)
    return [row[0] for row in cursor.fetchall()]


def get_matching_views_mysql(cursor, database, include_patterns, exclude_patterns):
    inc_sql, inc_params = build_like_conditions_mysql("TABLE_NAME", include_patterns, negate=False)
    exc_sql, exc_params = build_like_conditions_mysql("TABLE_NAME", exclude_patterns, negate=True)
    sql = f"""
        SELECT TABLE_NAME
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = %s
          AND TABLE_TYPE = 'VIEW'
          AND {inc_sql} AND {exc_sql}
        ORDER BY TABLE_NAME
    """
    cursor.execute(sql, [database] + inc_params + exc_params)
    return [row[0] for row in cursor.fetchall()]


def get_matching_procedures_mysql(cursor, database, include_patterns, exclude_patterns):
    inc_sql, inc_params = build_like_conditions_mysql("ROUTINE_NAME", include_patterns, negate=False)
    exc_sql, exc_params = build_like_conditions_mysql("ROUTINE_NAME", exclude_patterns, negate=True)
    sql = f"""
        SELECT ROUTINE_NAME
        FROM information_schema.ROUTINES
        WHERE ROUTINE_SCHEMA = %s
          AND ROUTINE_TYPE = 'PROCEDURE'
          AND {inc_sql} AND {exc_sql}
        ORDER BY ROUTINE_NAME
    """
    cursor.execute(sql, [database] + inc_params + exc_params)
    return [row[0] for row in cursor.fetchall()]


def format_length_mysql(char_len, num_prec, num_scale):
    if char_len is not None:
        return char_len
    if num_prec is not None:
        return f"{num_prec},{num_scale}" if num_scale else num_prec
    return None


def get_table_columns_mysql(cursor, database, table_name):
    """반환: [{field_id, pk, null, type, length, default, fk, desc(항상 None-여기선 채우지 않음)}]"""
    sql = """
        SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE, COLUMN_KEY, COLUMN_DEFAULT,
               CHARACTER_MAXIMUM_LENGTH, NUMERIC_PRECISION, NUMERIC_SCALE
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s
        ORDER BY ORDINAL_POSITION
    """
    cursor.execute(sql, [database, table_name])
    fields = []
    for column_name, data_type, is_nullable, column_key, column_default, char_len, num_prec, num_scale in cursor.fetchall():
        fields.append({
            "field_id": column_name,
            "pk": "PK" if column_key == "PRI" else None,
            "null": "Y" if is_nullable == "YES" else "NN",
            "type": data_type,
            "length": format_length_mysql(char_len, num_prec, num_scale),
            "default": column_default,
            "fk": None,
            "desc": None,  # Schema_Description에서 나중에 채움
        })
    return fields


def get_procedure_params_mysql(cursor, database, proc_name):
    sql = """
        SELECT PARAMETER_NAME, PARAMETER_MODE, DATA_TYPE,
               CHARACTER_MAXIMUM_LENGTH, NUMERIC_PRECISION, NUMERIC_SCALE
        FROM information_schema.PARAMETERS
        WHERE SPECIFIC_SCHEMA=%s AND SPECIFIC_NAME=%s AND PARAMETER_NAME IS NOT NULL
        ORDER BY ORDINAL_POSITION
    """
    cursor.execute(sql, [database, proc_name])
    params = []
    for param_name, param_mode, data_type, char_len, num_prec, num_scale in cursor.fetchall():
        params.append({
            "param_id": param_name,
            "inout": param_mode or "IN",
            "null": None,
            "type": data_type,
            "length": format_length_mysql(char_len, num_prec, num_scale),
            "default": None,  # MySQL 프로시저 파라미터는 기본값 개념 없음
            "desc": None,
        })
    return params


def get_view_summary_mysql(cursor, database, view_name):
    """
    MySQL 뷰의 "구조 요약(참고용)". build_view_summary()는 엔진과 무관한 순수
    텍스트 로직이라 SQL Server와 그대로 재사용한다. 참조 테이블은
    information_schema.VIEW_TABLE_USAGE(MySQL 8.0+)로, 정의 텍스트는
    information_schema.VIEWS.VIEW_DEFINITION으로 가져온다.
    """
    referenced = []
    try:
        cursor.execute(
            """
            SELECT DISTINCT TABLE_SCHEMA, TABLE_NAME
            FROM information_schema.VIEW_TABLE_USAGE
            WHERE VIEW_SCHEMA=%s AND VIEW_NAME=%s
            """,
            [database, view_name],
        )
        referenced = sorted({f"{s}.{n}" for s, n in cursor.fetchall()})
    except Exception as e:
        # 오래된 MySQL 버전이라 VIEW_TABLE_USAGE가 없을 수도 있음 - 참조 목록만 생략. 뷰마다 반복되므로 한 번만 기록한다.
        if not _ERR.get("view_usage_warned"):
            _ERR["view_usage_warned"] = True
            log_warning("뷰의 참조 목록(information_schema.VIEW_TABLE_USAGE)을 읽지 못해 생략함(MySQL 5.7 등에서는 정상일 수 있음)", exc=e, database=database)

    cursor.execute(
        "SELECT VIEW_DEFINITION FROM information_schema.VIEWS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
        [database, view_name],
    )
    row = cursor.fetchone()
    definition_text = row[0] if row else None

    return build_view_summary(definition_text, referenced)


def find_mysql_orphans(desc_map, live_keys, live_items):
    """
    Schema_Description에는 있는데 실제 DB에는 더 이상 없는 것들을 찾는다.
    desc_map: {(object_type, object_name): parsed_json} - load_schema_descriptions_mysql 결과
    live_keys: 현재 실제로 존재하는 (object_type, object_name) 집합
    live_items: {(object_type, object_name): set(현재 실제 컬럼/파라미터명)}
                (통째로 고아인 객체는 여기 없어도 됨 - 아래서 먼저 걸러짐)
    반환: (orphan_objects: [(object_type, object_name)],
           orphan_items: [(object_type, object_name, item_key, item_name)])
    """
    # FK 행(object_type=FK)은 객체가 아니라 FK 정보 저장용이라 여기서는 판정하지 않는다 (FK 고아 정리는 별도 단계에서 처리).
    orphan_objects = [key for key in desc_map if key not in live_keys and key[0] != META_TYPE_FK]
    orphan_object_set = set(orphan_objects)

    orphan_items = []
    for key, entry in desc_map.items():
        if key in orphan_object_set or key[0] == META_TYPE_FK:
            continue  # 객체 자체가 고아면 항목 단위까지 따질 필요 없음 (통째로 삭제 대상). FK 행은 판정 대상이 아님
        object_type, object_name = key
        item_key = META_KEY_PARAMS if object_type == META_TYPE_PROCEDURE else META_KEY_COLUMNS
        stored_items = entry.get(item_key, {}) or {}
        live_item_names = live_items.get(key, set())
        for item_name in stored_items:
            if item_name not in live_item_names:
                orphan_items.append((object_type, object_name, item_key, item_name))
        if object_type == META_TYPE_TABLE:   # 컬럼 논리명(logical_columns)도 실제 컬럼이 사라졌으면 고아
            for item_name in (entry.get(META_KEY_LOGICAL_COLUMNS, {}) or {}):
                if item_name not in live_item_names:
                    orphan_items.append((object_type, object_name, META_KEY_LOGICAL_COLUMNS, item_name))

    return orphan_objects, orphan_items


def find_mysql_fk_orphans(desc_map, live_table_names, live_columns):
    """
    관리 테이블의 FK 행 중 '자식' 쪽이 실제 DB에서 사라진 것을 찾는다 (설명 고아와 같은 원칙).
    - orphan_fk_tables: FK 행의 테이블이 실제 DB에 테이블로 없음 -> 그 FK 행 전체가 정리 대상
    - orphan_fk_columns: 테이블은 있는데 FK 키(자식 컬럼)가 그 테이블의 실제 컬럼에 없음 -> 그 키만 정리 대상
    부모 쪽이 사라진 FK는 고아가 아니다(자식은 살아 있고, 참조 대상 확인 경고의 대상이다).
    live_table_names: 실제 DB의 테이블 이름 전체(이번 실행의 패턴과 무관)  /  live_columns: {테이블: set(실제 컬럼 이름)}
    반환: (orphan_fk_tables: [테이블], orphan_fk_columns: [(테이블, 컬럼)])
    """
    live = set(live_table_names)
    orphan_tables, orphan_columns = [], []
    for (object_type, object_name), entry in desc_map.items():
        if object_type != META_TYPE_FK:
            continue
        if object_name not in live:
            orphan_tables.append(object_name)
            continue
        stored = entry.get(META_KEY_FKS, {}) if isinstance(entry, dict) else {}
        live_cols = {str(c).casefold() for c in live_columns.get(object_name, set())}   # 컬럼 이름은 대소문자를 구분하지 않는다
        if isinstance(stored, dict):
            for col in stored:
                if str(col).casefold() not in live_cols:
                    orphan_columns.append((object_name, col))
    return sorted(orphan_tables), sorted(orphan_columns)


def append_del_log(database, orphan_objects, orphan_items, orphan_fk_tables=(), orphan_fk_columns=()):
    """
    고아 데이터가 발견될 때마다 exe와 같은 폴더의 del_log.txt에 시각/내용을 누적 기록한다.
    (정리 SQL 파일은 실행 때마다 덮어써지지만, 이 로그는 계속 쌓여서 이력을 남긴다)
    BOM 없는 순수 utf-8로 기록 - append 모드에서 매번 BOM이 붙는 걸 방지하기 위함.
    """
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"===== {timestamp} - {database} ====="]
    for object_type, object_name in orphan_objects:
        lines.append(f"[객체 삭제 대상] {object_type} {object_name}")
    for object_type, object_name, item_key, item_name in orphan_items:
        lines.append(f"[항목 삭제 대상] {object_type} {object_name} - {item_key}.{item_name}")
    for tbl in orphan_fk_tables:
        lines.append(f"[FK 행 삭제 대상] {tbl} (자식 테이블이 실제 DB에 없음)")
    for tbl, col in orphan_fk_columns:
        lines.append(f"[FK 항목 삭제 대상] {tbl} - {META_KEY_FKS}.{col} (자식 컬럼이 실제 테이블에 없음)")
    lines.append("")

    with open(resolve_path(RUNTIME["del_log_file"]), "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def build_mysql_fk_delete_sql(database, table_name, deletions):
    """
    칸을 비운 FK를 관리 테이블의 FK 행에서 지우는 SQL (설명 행과 업무 테이블은 건드리지 않는다).
    deletions: {컬럼: 문서를 뽑은 시점의 값(스냅샷)}
    - 조건부 삭제: 그 컬럼의 현재 저장 값이 스냅샷과 '정확히 같을 때만' 지운다. 문서를 뽑은 뒤 다른 사람이 FK를 바꿨으면 지우지 않는다.
      비교는 JSON 경로가 아니라 JSON_CONTAINS(description, JSON_OBJECT('fks', JSON_OBJECT(컬럼, 값)))로 한다(경로에 컬럼 이름을 쓰면
      '-a', 역슬래시가 든 이름에서 오류가 났던 문제가 재발하므로).
    - 키 삭제는 JSON_MERGE_PATCH의 NULL 패치(경로 없음). 컬럼마다 UPDATE 한 문장이다.
    - 마지막 컬럼까지 지워 FK 행이 비면(fks가 빈 객체) 그 행을 지운다. 모든 UPDATE/DELETE에 WHERE가 있다.
    값이 없으면 None.
    """
    items = [(col, str(val)) for col, val in deletions.items() if has_value(val)]
    if not items:
        return None
    meta = RUNTIME["mysql_meta_table"]
    where_base = (f"WHERE db_name = {mysql_str(database)} AND object_type = '{META_TYPE_FK}' AND object_name = {mysql_str(table_name)}")
    stmts = []
    for col, snap in items:
        stmts.append(
            f"UPDATE {meta}\n"
            f"SET description = JSON_MERGE_PATCH(description, {mysql_json_patch({META_KEY_FKS: {col: None}})})\n"
            f"{where_base}\n"
            f"  AND JSON_CONTAINS(description, {mysql_json_patch({META_KEY_FKS: {col: snap}})});"
        )
    stmts.append(f"DELETE FROM {meta}\n{where_base}\n  AND JSON_LENGTH(description, '$.{META_KEY_FKS}') = 0;")
    return "\n".join(stmts)


def build_mysql_orphan_cleanup_sql(database, orphan_objects, orphan_items, orphan_fk_tables=(), orphan_fk_columns=()):
    """
    고아 객체는 DELETE로 행 자체를 제거하고, 고아 항목(컬럼/파라미터)은
    JSON_MERGE_PATCH로 그 키만 삭제한다 (같은 객체의 나머지 설명은 보존).
    FK 고아(orphan_fk_tables / orphan_fk_columns)는 같은 파일에 합친다: 자식 테이블이 사라졌으면 그 FK 행을 삭제,
    자식 컬럼이 사라졌으면 그 키만 제거하고(경로 없는 JSON_MERGE_PATCH) 비어 버린 FK 행은 지운다.
    정리할 게 하나도 없으면 None 반환.
    """
    statements = []

    for object_type, object_name in orphan_objects:
        statements.append(
            f"-- 고아 객체(실제 DB에 더 이상 없음) 삭제: {sql_comment(object_type)} {sql_comment(object_name)}"
        )
        statements.append(
            f"DELETE FROM {RUNTIME['mysql_meta_table']} "
            f"WHERE db_name = {mysql_str(database)} "
            f"AND object_type = '{object_type}' "
            f"AND object_name = {mysql_str(object_name)};"
        )

    for object_type, object_name, item_key, item_name in orphan_items:
        statements.append(
            f"-- 고아 항목(실제 컬럼/파라미터에 더 이상 없음) 제거: "
            f"{sql_comment(object_type)} {sql_comment(object_name)}.{sql_comment(item_name)}"
        )
        statements.append(
            f"UPDATE {RUNTIME['mysql_meta_table']} "
            f"SET description = JSON_MERGE_PATCH(description, {mysql_json_patch({item_key: {item_name: None}})}) "
            f"WHERE db_name = {mysql_str(database)} "
            f"AND object_type = '{object_type}' "
            f"AND object_name = {mysql_str(object_name)};"
        )

    fk_where = lambda tbl: (f"WHERE db_name = {mysql_str(database)} AND object_type = '{META_TYPE_FK}' AND object_name = {mysql_str(tbl)}")
    for tbl in orphan_fk_tables:
        statements.append(f"-- 고아 FK(자식 테이블이 실제 DB에 더 이상 없음) 삭제: {sql_comment(tbl)}")
        statements.append(f"DELETE FROM {RUNTIME['mysql_meta_table']} {fk_where(tbl)};")
    cols_by_table = {}
    for tbl, col in orphan_fk_columns:
        cols_by_table.setdefault(tbl, []).append(col)
    for tbl, cols in cols_by_table.items():
        for col in cols:
            statements.append(f"-- 고아 FK(자식 컬럼이 실제 테이블에 더 이상 없음) 제거: {sql_comment(tbl)}.{sql_comment(col)}")
            statements.append(
                f"UPDATE {RUNTIME['mysql_meta_table']} "
                f"SET description = JSON_MERGE_PATCH(description, {mysql_json_patch({META_KEY_FKS: {col: None}})}) "
                f"{fk_where(tbl)};"
            )
        statements.append(f"DELETE FROM {RUNTIME['mysql_meta_table']} {fk_where(tbl)} AND JSON_LENGTH(description, '$.{META_KEY_FKS}') = 0;")

    if not statements:
        return None

    header = [
        f"-- {sql_comment(database)} {RUNTIME['mysql_meta_table']} 고아 데이터 정리 SQL (자동 생성)",
        "-- 실제 DB에 더 이상 존재하지 않는 테이블/뷰/프로시저(또는 컬럼/파라미터)에 대해",
        f"-- {RUNTIME['mysql_meta_table']}에만 남아있는 설명을 삭제/정리합니다.",
        "-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않습니다.",
        "-- 주의: 삭제는 되돌릴 수 없습니다. 실행 전 반드시 직접 검토하세요. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)",
        "",
        *MYSQL_SESSION_PREAMBLE,
        "",
        f"USE `{mysql_ident(database)}`;",
        "",
    ]
    return "\n".join(header + statements)


def build_mysql_upsert_sql(database, object_type, object_name, top_level_desc_key,
                            top_level_desc_value, items, item_key):
    """
    관리 테이블에 대한 INSERT ... ON DUPLICATE KEY UPDATE 문 1개를 생성.
    - 최초 삽입(신규 객체)인 경우: VALUES(...)에 실제 새 값이 이미 채워진 JSON이 그대로 들어감
      (ON DUPLICATE KEY UPDATE는 충돌이 없으면 전혀 실행되지 않으므로, 여기 넣는 JSON 자체가
       최종 값이어야 한다)
    - 이미 있는 객체인 경우: JSON_MERGE_PATCH로 지정한 키만 부분 갱신 — 이미 저장된 다른
      컬럼/파라미터 설명은 절대 건드리지 않는다 (재접속/병합 없이 한 문장으로 안전하게 처리)

    JSON 구조: {top_level_desc_key: "...", item_key: {item_name: "설명", ...}}
    키는 경로 표현식이 아니라 문자열 리터럴로 주므로(mysql_json_patch 참고) 이름에 어떤 글자가 있어도 안전하다.
    """
    # 엑셀 셀이 숫자(2024)나 날짜로 읽혀도 신규 삽입(JSON 리터럴)과 갱신에서 타입이 달라지지 않도록
    # 모든 값을 문자열로 통일한다 (예전에는 신규 삽입만 숫자로 저장됐다).
    top_value = str(top_level_desc_value) if has_value(top_level_desc_value) else None
    item_values = {name: str(value) for name, value in items if has_value(value)}

    patch = {}
    if top_value is not None:
        patch[top_level_desc_key] = top_value
    if item_values:
        patch[item_key] = item_values
    if not patch:
        return None  # 채울 값이 하나도 없으면 SQL 생성 안 함

    initial_json = json.dumps({top_level_desc_key: top_value if top_value is not None else "", item_key: item_values},
                              ensure_ascii=False)
    return (
        f"INSERT INTO {RUNTIME['mysql_meta_table']} (db_name, object_type, object_name, description)\n"
        f"VALUES ({mysql_str(database)}, '{object_type}', {mysql_str(object_name)}, {mysql_str(initial_json)})\n"
        f"ON DUPLICATE KEY UPDATE\n"
        f"  description = JSON_MERGE_PATCH(description, {mysql_json_patch(patch)});"
    )


def build_mysql_fk_upsert_sql(database, table_name, cells):
    """
    문서의 FK 칸(정규화된 문자열)을 관리 테이블의 FK 행에 저장하는 INSERT ... ON DUPLICATE KEY UPDATE 1개를 만든다.
    cells: {자식 컬럼: "관계명:부모테이블.부모컬럼" 또는 "부모테이블.부모컬럼"} (값이 있는 것만 사용)
    - 처음 저장하는 테이블: VALUES의 JSON에 값이 이미 채워져 들어간다.
    - 이미 있는 테이블: JSON_MERGE_PATCH로 지정한 컬럼만 갱신하고, 같은 행의 다른 컬럼 FK는 건드리지 않는다.
      행에 fks 키가 없어도(수작업 등) 알아서 만들어지고 다른 키는 보존된다.
    설명 행(TABLE 등)과는 object_type이 달라 서로 영향이 없다. 물리 FK 구문은 만들지 않는다.
    값이 하나도 없으면 None.
    """
    fk_values = {col: str(val) for col, val in cells.items() if has_value(val)}
    if not fk_values:
        return None
    initial_json = json.dumps({META_KEY_FKS: fk_values}, ensure_ascii=False)
    return (
        f"INSERT INTO {RUNTIME['mysql_meta_table']} (db_name, object_type, object_name, description)\n"
        f"VALUES ({mysql_str(database)}, '{META_TYPE_FK}', {mysql_str(table_name)}, {mysql_str(initial_json)})\n"
        f"ON DUPLICATE KEY UPDATE\n"
        f"  description = JSON_MERGE_PATCH(description, {mysql_json_patch({META_KEY_FKS: fk_values})});"
    )


def build_mysql_logical_upsert_sql(database, table_name, table_value, col_values):
    """
    논리명을 관리 테이블의 TABLE 행 JSON에 저장하는 INSERT ... ON DUPLICATE KEY UPDATE 1개를 만든다(설명과 같은 행, 키만 다르다).
    table_value: 테이블 논리명 또는 None / col_values: {컬럼: 논리명}
    - 처음 저장하는 테이블(행 없음): VALUES의 JSON에 값이 이미 채워져 들어간다(설명 칸은 빈 문자열로 시작).
    - 이미 있는 행: JSON_MERGE_PATCH로 logical_name / logical_columns의 해당 키만 갱신하고 설명과 다른 컬럼 논리명은 건드리지 않는다.
    저장할 값이 없으면 None.
    """
    values = {c: str(v) for c, v in col_values.items() if has_value(v)}
    patch = {}
    if has_value(table_value):
        patch[META_KEY_LOGICAL_NAME] = str(table_value)
    if values:
        patch[META_KEY_LOGICAL_COLUMNS] = values
    if not patch:
        return None
    initial = {META_KEY_TABLE_DESC: "", META_KEY_COLUMNS: {}}
    initial.update(patch)
    return (
        f"INSERT INTO {RUNTIME['mysql_meta_table']} (db_name, object_type, object_name, description)\n"
        f"VALUES ({mysql_str(database)}, '{META_TYPE_TABLE}', {mysql_str(table_name)}, {mysql_str(json.dumps(initial, ensure_ascii=False))})\n"
        f"ON DUPLICATE KEY UPDATE\n"
        f"  description = JSON_MERGE_PATCH(description, {mysql_json_patch(patch)});"
    )


def build_mysql_logical_delete_sql(database, table_name, table_snapshot, col_snapshots):
    """
    칸을 비운 논리명을 TABLE 행 JSON에서 지우는 SQL(설명은 건드리지 않는다). 조건부 삭제: 현재 저장 값이 스냅샷과 '정확히 같을 때만' 지운다
    (비교는 JSON 경로가 아니라 JSON_CONTAINS로 해서 이름에 '-'나 역슬래시가 있어도 안전). 키 삭제는 JSON_MERGE_PATCH의 NULL 패치.
    table_snapshot: 테이블 논리명 스냅샷 또는 None / col_snapshots: {컬럼: 스냅샷}. 모든 UPDATE에 WHERE가 있다. 지울 것이 없으면 None.
    """
    meta = RUNTIME["mysql_meta_table"]
    where_base = f"WHERE db_name = {mysql_str(database)} AND object_type = '{META_TYPE_TABLE}' AND object_name = {mysql_str(table_name)}"
    stmts = []
    if has_value(table_snapshot):
        stmts.append(
            f"UPDATE {meta}\n"
            f"SET description = JSON_MERGE_PATCH(description, {mysql_json_patch({META_KEY_LOGICAL_NAME: None})})\n"
            f"{where_base}\n"
            f"  AND JSON_CONTAINS(description, {mysql_json_patch({META_KEY_LOGICAL_NAME: str(table_snapshot)})});"
        )
    for col, snap in col_snapshots.items():
        if not has_value(snap):
            continue
        stmts.append(
            f"UPDATE {meta}\n"
            f"SET description = JSON_MERGE_PATCH(description, {mysql_json_patch({META_KEY_LOGICAL_COLUMNS: {col: None}})})\n"
            f"{where_base}\n"
            f"  AND JSON_CONTAINS(description, {mysql_json_patch({META_KEY_LOGICAL_COLUMNS: {col: str(snap)}})});"
        )
    return "\n".join(stmts) if stmts else None


# =========================================================
# 3. 엑셀 생성 (원본 서식 복제)
# =========================================================

TEMPLATE_PATH = None  # 최초 1회 로드한 스타일 원본 워크북 경로 (동일 폴더에 위치)


def load_style_templates(template_path):
    """
    원본 Table Schema 서식 파일에서 4가지 행 역할별 스타일을 추출한다.
      label_row1 : System / DB Category 행
      label_row2 : Table(Procedure) Name / Description 행
      header_row : 컬럼 헤더 행
      data_row   : 데이터 행
    """
    tpl_path = resolve_path(template_path)
    try:
        src_wb = openpyxl.load_workbook(tpl_path)
        src_ws = src_wb["Table Schema"]
    except Exception as e:
        log_error("명세서 서식 양식 파일을 열 수 없음", exc=e, extra_lines=["양식 파일 상태: " + describe_file_facts(tpl_path)],
                  hints=xlsx_open_hints(tpl_path, e) + (["양식 파일에 'Table Schema' 시트가 없음"] if isinstance(e, KeyError) else []), file=tpl_path)
        raise

    def cell_style(r, c):
        cell = src_ws.cell(row=r, column=c)
        return {
            "font": copy(cell.font),
            "fill": copy(cell.fill),
            "border": copy(cell.border),
            "alignment": copy(cell.alignment),
        }

    styles = {
        "label_row1": {c: cell_style(1, c) for c in range(1, 9)},
        "label_row2": {c: cell_style(2, c) for c in range(1, 9)},
        "header_row": {c: cell_style(3, c) for c in range(1, 9)},
        "data_row": {c: cell_style(4, c) for c in range(1, 9)},
    }
    col_widths = {
        get_column_letter(c): src_ws.column_dimensions[get_column_letter(c)].width
        for c in range(1, 9)
    }
    return styles, col_widths


def normalize_newlines(text):
    """
    CRLF, 단독 CR(구형 Mac 방식), 단독 LF 등 어떤 줄바꿈 조합으로 들어오더라도
    내부적으로는 LF 하나로 통일한다. DB/에디터/OS에 따라 줄바꿈 문자가 섞여
    들어와도 항상 동일하게 처리되게 하기 위한 안전장치.
    """
    if text is None:
        return text
    return str(text).replace("\r\n", "\n").replace("\r", "\n")


def apply_multiline_wrap(ws, row, col, text):
    """
    설명 텍스트에 줄바꿈이 포함돼 있으면(\\n, \\r, \\r\\n 어떤 조합이든) 해당 셀에
    wrap_text 적용하고, 줄 수에 비례해 행 높이를 늘려서 잘려 보이지 않게 한다.
    셀 값 자체도 정규화된 텍스트로 다시 써서, \\r 단독으로 들어온 값이 화면에
    이상한 문자로 보이는 것을 방지한다.
    """
    if not text:
        return
    normalized = normalize_newlines(text)
    if "\n" not in normalized:
        return
    cell = ws.cell(row=row, column=col)
    cell.value = normalized
    cell.alignment = Alignment(
        horizontal=cell.alignment.horizontal,
        vertical=cell.alignment.vertical,
        wrap_text=True,
    )
    line_count = normalized.count("\n") + 1
    needed_height = max(15 * line_count, 15)
    current = ws.row_dimensions[row].height or 15
    ws.row_dimensions[row].height = max(current, needed_height)


def apply_style(ws, r, c, style):
    cell = ws.cell(row=r, column=c)
    cell.font = copy(style["font"])
    cell.fill = copy(style["fill"])
    cell.border = copy(style["border"])
    cell.alignment = copy(style["alignment"])
    return cell


def write_view_block(ws, styles, start_row, system, dbcat, view_name, desc, summary, fields, fk_enabled=True, snapshot=False):
    """
    View Schema 블록. write_table_block과 동일한 8열 구조에,
    System/View Name/Description 다음에 "구조 요약(참고용)" 행을 하나 추가한다.
    이 행은 사람이 채우는 항목이 아니라 sys.sql_expression_dependencies /
    OBJECT_DEFINITION()에서 자동으로 뽑아낸 참고 정보이며, 역방향(설명 반영 SQL
    생성)에서는 완전히 무시된다.
    """
    r = start_row
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=5)
    ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=8)
    vals = {1: "System", 2: system, 6: "DB Category", 7: dbcat}
    for c in range(1, 9):
        cell = apply_style(ws, r, c, styles["label_row1"][c])
        if c in vals:
            cell.value = vals[c]
    r += 1

    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=5)
    ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=8)
    vals = {1: "View Name", 2: view_name, 6: "Descriptoin", 7: desc}
    for c in range(1, 9):
        cell = apply_style(ws, r, c, styles["label_row2"][c])
        if c in vals:
            cell.value = vals[c]
    apply_multiline_wrap(ws, r, 7, desc)
    r += 1

    # 구조 요약(참고용) 행 — 라벨(1열) + 값(2~8열 병합)
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
    label_cell = apply_style(ws, r, 1, styles["label_row2"][1])
    label_cell.value = "구조 요약(참고용)"
    value_cell = apply_style(ws, r, 2, styles["data_row"][8])
    for c in range(3, 9):
        apply_style(ws, r, c, styles["data_row"][8])
    value_cell.value = summary
    apply_multiline_wrap(ws, r, 2, summary)
    r += 1

    headers = {1: "Field ID", 2: "PK", 3: "Null", 4: "Type", 5: "Length",
               6: "Default", 7: FK_HEADER_ENABLED if fk_enabled else FK_HEADER_DISABLED, 8: "Field Description"}
    for c in range(1, 9):
        cell = apply_style(ws, r, c, styles["header_row"][c])
        cell.value = headers[c]
    if snapshot:   # 테이블 블록과 같은 숨김 스냅샷 열의 머리글(이 문자열이 있어야 스냅샷이 있는 블록)
        ws.cell(row=r, column=FK_SNAPSHOT_COLUMN).value = FK_SNAPSHOT_HEADER
    r += 1

    for f in fields:
        vals = {1: f["field_id"], 2: f["pk"], 3: f["null"], 4: f["type"],
                5: f["length"], 6: f["default"], 7: f["fk"], 8: f["desc"]}
        for c in range(1, 9):
            cell = apply_style(ws, r, c, styles["data_row"][c])
            cell.value = vals[c]
        apply_multiline_wrap(ws, r, 8, f["desc"])
        if snapshot:   # 문서를 뽑은 시점의 FK 값(비어 있으면 빈 칸)
            ws.cell(row=r, column=FK_SNAPSHOT_COLUMN).value = f.get("fk_snapshot")
        r += 1

    return r + 1


def _set_text_cell(cell, value):
    """논리명 셀에 값을 문자열로 고정해서 넣는다('='로 시작하는 값이 수식으로 저장되어 읽을 때 사라지는 것을 막는다). 값이 없으면 비운다."""
    if value is None or str(value) == "":
        cell.value = None
        return cell
    cell.value = str(value)
    cell.data_type = "s"
    return cell


def write_table_block(ws, styles, start_row, system, dbcat, table_name, desc, fields, fk_enabled=True, snapshot=False, logical=False, table_logical=None):
    """
    테이블 블록 하나를 쓴다. logical=True이면 논리명 열(J)과 숨김 스냅샷 열(K)을 함께 쓴다:
    테이블 논리명은 첫 줄 J(라벨)와 둘째 줄 J(값), 컬럼 논리명은 헤더 줄 J와 각 컬럼 줄 J. 스냅샷은 문서를 뽑은 시점의 값이다.
    필드 dict의 'logical'(현재 DB 값)을 쓰고, 'logical_snapshot'이 없으면 'logical'을 스냅샷으로 쓴다.
    """
    r = start_row
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=5)
    ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=8)
    vals = {1: "System", 2: system, 6: "DB Category", 7: dbcat}
    for c in range(1, 9):
        cell = apply_style(ws, r, c, styles["label_row1"][c])
        if c in vals:
            cell.value = vals[c]
    if logical:   # 논리명 열이 있는 블록의 표시(첫 줄 J = 라벨)
        apply_style(ws, r, LOGICAL_COLUMN, styles["label_row1"][6]).value = LOGICAL_NAME_HEADER
    r += 1

    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=5)
    ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=8)
    vals = {1: "Table Name", 2: table_name, 6: "Descriptoin", 7: desc}
    for c in range(1, 9):
        cell = apply_style(ws, r, c, styles["label_row2"][c])
        if c in vals:
            cell.value = vals[c]
    apply_multiline_wrap(ws, r, 7, desc)
    if logical:   # 테이블 논리명(둘째 줄 J)과 그 스냅샷(숨김 K)
        _set_text_cell(apply_style(ws, r, LOGICAL_COLUMN, styles["label_row2"][7]), table_logical)
        _set_text_cell(ws.cell(row=r, column=LOGICAL_SNAPSHOT_COLUMN), table_logical)
    r += 1

    headers = {1: "Field ID", 2: "PK", 3: "Null", 4: "Type", 5: "Length",
               6: "Default", 7: FK_HEADER_ENABLED if fk_enabled else FK_HEADER_DISABLED, 8: "Field Description"}
    for c in range(1, 9):
        cell = apply_style(ws, r, c, styles["header_row"][c])
        cell.value = headers[c]
    if snapshot:   # 숨김 스냅샷 열의 머리글(이 문자열이 있어야 스냅샷이 있는 블록)
        ws.cell(row=r, column=FK_SNAPSHOT_COLUMN).value = FK_SNAPSHOT_HEADER
    if logical:
        apply_style(ws, r, LOGICAL_COLUMN, styles["header_row"][8]).value = LOGICAL_NAME_HEADER
        ws.cell(row=r, column=LOGICAL_SNAPSHOT_COLUMN).value = LOGICAL_SNAPSHOT_HEADER
    r += 1

    for f in fields:
        vals = {1: f["field_id"], 2: f["pk"], 3: f["null"], 4: f["type"],
                5: f["length"], 6: f["default"], 7: f["fk"], 8: f["desc"]}
        for c in range(1, 9):
            cell = apply_style(ws, r, c, styles["data_row"][c])
            cell.value = vals[c]
        apply_multiline_wrap(ws, r, 8, f["desc"])
        if snapshot:   # 문서를 뽑은 시점의 FK 값(비어 있으면 빈 칸)
            ws.cell(row=r, column=FK_SNAPSHOT_COLUMN).value = f.get("fk_snapshot")
        if logical:
            _set_text_cell(apply_style(ws, r, LOGICAL_COLUMN, styles["data_row"][8]), f.get("logical"))
            _set_text_cell(ws.cell(row=r, column=LOGICAL_SNAPSHOT_COLUMN), f.get("logical_snapshot", f.get("logical")))
        r += 1

    return r + 1  # 블록 구분용 빈 행 1개 포함하여 다음 시작행 반환


def write_proc_block(ws, styles, start_row, system, dbcat, proc_name, desc, params):
    """Procedure Schema: FK 열 제거, 7열 구성. DB Category/Description 값은 F열 단독 배치(병합 없음)."""
    r = start_row

    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=5)
    for c in range(1, 8):
        apply_style(ws, r, c, styles["label_row1"][c])
    ws.cell(row=r, column=1).value = "System"
    ws.cell(row=r, column=2).value = system
    ws.cell(row=r, column=6).value = "DB Category"
    ws.cell(row=r, column=7).value = dbcat
    r += 1

    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=5)
    for c in range(1, 8):
        apply_style(ws, r, c, styles["label_row2"][c])
    ws.cell(row=r, column=1).value = "Procedure Name"
    ws.cell(row=r, column=2).value = proc_name
    ws.cell(row=r, column=6).value = "Description"
    ws.cell(row=r, column=7).value = desc
    apply_multiline_wrap(ws, r, 7, desc)
    r += 1

    headers = {1: "Param ID", 2: "In/Out", 3: "Null", 4: "Type",
               5: "Length", 6: "Default", 7: "Param Description"}
    for c in range(1, 8):
        cell = apply_style(ws, r, c, styles["header_row"][c])
        cell.value = headers[c]
    r += 1

    for p in params:
        vals = {1: p["param_id"], 2: p["inout"], 3: p["null"], 4: p["type"],
                5: p["length"], 6: p["default"], 7: p["desc"]}
        for c in range(1, 8):
            cell = apply_style(ws, r, c, styles["data_row"][c])
            cell.value = vals[c]
        apply_multiline_wrap(ws, r, 7, p["desc"])
        r += 1

    return r + 1


def spec_layout(missing_only):
    """
    명세서 블록의 열 구성을 정하는 단 하나의 정의. 전체 생성과 '설명 없는 항목만' 생성, MS SQL과 MySQL이 모두 이것을 쓴다.
    논리명 열(J)과 숨김 스냅샷 열(K)은 두 문서가 똑같이 갖는다(그래야 비어 있는 논리명을 '설명 없는 항목만' 문서에서도 채울 수 있다).
    FK 열만 다르다: 일부 컬럼/테이블만 들어 있는 '설명 없는 항목만' 문서는 FK를 확인하거나 지울 수 없어 머리글을 FK(제외)로 두고 스냅샷 열도 만들지 않는다.
    """
    return {"fk_enabled": not missing_only, "snapshot": not missing_only, "logical": True}


def setup_spec_sheet_columns(ws, col_widths, layout, has_logical=True):
    """시트 열 너비/숨김을 layout대로 설정한다. has_logical=False는 논리명 열이 없는 시트(뷰)."""
    for col, w in col_widths.items():
        ws.column_dimensions[col].width = w
    if layout["snapshot"]:   # FK 스냅샷(I열)은 사용자가 보는 화면에서는 숨겨 둔다
        ws.column_dimensions[get_column_letter(FK_SNAPSHOT_COLUMN)].hidden = True
    if has_logical and layout["logical"]:
        ws.column_dimensions[get_column_letter(LOGICAL_COLUMN)].width = LOGICAL_COLUMN_WIDTH   # 논리명 열(보임)
        ws.column_dimensions[get_column_letter(LOGICAL_SNAPSHOT_COLUMN)].hidden = True        # 논리명 스냅샷(숨김)


def select_rows_to_write(missing_only, obj_desc, rows, desc_key, obj_logical=None, check_logical=False):
    """
    문서에 쓸 행을 고르는 단 하나의 규칙. 전체 생성은 모든 행. '설명 없는 항목만'은 설명이 비어 있는 행
    (check_logical=True이면 논리명이 비어 있는 행도) 만 쓴다. 객체 자체(테이블 등)의 설명/논리명이 비어 있어도 그 객체 블록은 쓴다.
    반환: 블록에 쓸 행 목록. 이 객체를 문서에서 통째로 뺄 때는 None.
    check_logical에 쓰는 행 dict에는 'logical' 값이 미리 들어 있어야 한다.
    """
    if not missing_only:
        return list(rows)
    picked = [r for r in rows if not has_value(r.get(desc_key)) or (check_logical and not has_value(r.get("logical")))]
    obj_missing = not has_value(obj_desc) or (check_logical and not has_value(obj_logical))
    if not obj_missing and not picked:
        return None
    return picked


def sanitize_filename(name):
    """Windows 파일시스템 금지문자만 치환, 공백은 유지"""
    forbidden = r'\/:*?"<>|'
    return "".join("_" if ch in forbidden else ch for ch in name)


# =========================================================
# 4. 메인
# =========================================================

def sanitize_sheet_name(name):
    """Excel 시트명 금지문자(: \\ / ? * [ ]) 제거 및 31자 제한 처리"""
    forbidden = r':\/?*[]'
    cleaned = "".join("_" if ch in forbidden else ch for ch in name)
    return cleaned[:31]


def run_generate_schema():
    set_menu("2번 메뉴(명세서 생성)")
    set_stage("입력")
    inputs = collect_inputs()
    if inputs["engine"] == "mysql":
        run_generate_schema_mysql(inputs)
    else:
        run_generate_schema_mssql(inputs)


def run_generate_schema_mssql(inputs):
    catalogs = inputs["catalogs"]
    missing_only = inputs["missing_only"]
    layout = spec_layout(missing_only)   # 열 구성은 전체/설명 없는 항목만이 한 곳에서 정한다
    fk_settings = RUNTIME["fk"]  # collect_inputs에서 config.ini 기준으로 적용됨

    # 스타일 템플릿은 exe와 같은 폴더의 style_template.xlsx (원본 1건) 사용, 카탈로그 순회 전 1회만 로딩
    styles, col_widths = load_style_templates(RUNTIME["style_template_file"])

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    total_tables = 0
    total_procs = 0
    total_views = 0
    fk_pending_checks, fk_columns_by_catalog = [], {}   # 부모 확인은 모든 카탈로그를 읽은 뒤 한꺼번에(다른 카탈로그/뷰 부모를 경고하지 않기 위해)

    for catalog in catalogs:
        print(f"\n=== [{catalog}] 처리 중 ===")
        set_stage("접속", catalog=catalog)
        try:
            conn = connect(
                inputs["server"], catalog,
                auth_type=inputs["auth_type"],
                sql_login=inputs["sql_login"],
                sql_password=inputs["sql_password"],
            )
        except Exception as e:
            report_error(f"'{catalog}' 연결 실패", exc=e, catalog=catalog)
            continue

        cursor = conn.cursor()
        set_stage("조회", catalog=catalog)

        tables = get_matching_tables(cursor, inputs["table_include_patterns"], inputs["table_exclude_patterns"])
        procedures = get_matching_procedures(cursor, inputs["proc_include_patterns"], inputs["proc_exclude_patterns"])
        views = get_matching_views(cursor, inputs["view_include_patterns"], inputs["view_exclude_patterns"])

        # --- Table Schema (카탈로그별 탭) ---
        ws1 = wb.create_sheet(sanitize_sheet_name(f"Table Schema_{catalog}"))
        setup_spec_sheet_columns(ws1, col_widths, layout)

        row = 1
        written_tables = 0
        # 전체 생성(머리글 FK)만 저장된 FK를 읽는다. '설명 없는 항목만'(머리글 FK(제외))은 FK를 읽지 않는다.
        catalog_fks = {} if missing_only else get_catalog_fks(cursor, fk_settings["property_name"])
        catalog_logicals = get_catalog_logical_names(cursor)   # 논리명 열은 두 문서가 같다(비어 있는 논리명을 '설명 없는 항목만' 문서에서도 채울 수 있게)
        fk_stats = {"filled": 0, "problems": [], "stale": []}
        fk_filled_tables = set()
        fk_filled_entries = []   # 참조 대상 확인용: (자식 테이블/뷰, 자식 컬럼, 채운 FK 값)
        for object_id, table_name, table_desc in tables:
            fields = get_table_columns(cursor, object_id)
            if not missing_only and object_id in catalog_fks:
                fk_fill = fill_fk_cells(fields, catalog_fks[object_id], fk_settings)
                fk_filled_entries += [(table_name, f["field_id"], f["fk"]) for f in fields if f.get("fk")]
                fk_stats["filled"] += fk_fill["filled"]
                fk_stats["problems"] += [(table_name,) + pr for pr in fk_fill["problems"]]
                fk_stats["stale"] += [(table_name,) + st for st in fk_fill["stale"]]
                fk_filled_tables.add(object_id)
            lg = catalog_logicals.get(object_id, {"table": None, "columns": {}})
            table_logical = lg["table"]
            for f in fields:
                f["logical"] = lg["columns"].get(f["field_id"])
            fields_to_write = select_rows_to_write(missing_only, table_desc, fields, "desc", table_logical, check_logical=True)
            if fields_to_write is None:
                continue  # 설명과 논리명이 이미 다 채워져 있으면 통째로 건너뜀
            written_tables += 1
            row = write_table_block(
                ws1, styles, row,
                system=inputs["system_name"], dbcat=catalog,
                table_name=table_name, desc=table_desc, fields=fields_to_write,
                table_logical=table_logical, **layout
            )
        total_tables += written_tables

        # --- Table Type Schema: 사용자 지정 테이블 형식(MS SQL 전용). 형식이 하나도 없으면 시트를 만들지 않는다(기존 사용자에게 변화 없음) ---
        table_types = get_matching_table_types(cursor, inputs.get("table_type_include_patterns", []), inputs.get("table_type_exclude_patterns", []))
        written_types = 0
        if table_types:
            ws_tt = wb.create_sheet(sanitize_sheet_name(f"Table Type Schema_{catalog}"))
            for col, w in col_widths.items():
                ws_tt.column_dimensions[col].width = w
            row_tt = 1
            for type_object_id, type_schema, type_name, type_desc in table_types:
                tt_fields = get_table_columns(cursor, type_object_id)   # 형식의 컬럼(내부 객체의 sys.columns)
                tt_descs = get_table_type_column_descs(cursor, type_schema, type_name, type_object_id)   # 형식당 한 번. 쓰기와 같은 방식(TYPE + COLUMN)
                for tt_f in tt_fields:
                    if has_value(tt_descs.get(tt_f["field_id"])):
                        tt_f["desc"] = tt_descs[tt_f["field_id"]]
                tt_fields_to_write = select_rows_to_write(missing_only, type_desc, tt_fields, "desc")
                if tt_fields_to_write is None:
                    continue
                written_types += 1
                # 형식에는 FK가 없다: 머리글 FK(제외), 스냅샷 열 없음
                row_tt = write_table_block(ws_tt, styles, row_tt, system=inputs["system_name"], dbcat=catalog, table_name=type_name,
                                           desc=type_desc, fields=tt_fields_to_write, fk_enabled=False)
            print(f"  사용자 지정 테이블 형식 {len(table_types)}건 중 {written_types}건({'설명 없는 항목만' if missing_only else '전체'}) 기록됨.")

        # --- Procedure Schema (카탈로그별 탭) ---
        ws2 = wb.create_sheet(sanitize_sheet_name(f"Procedure Schema_{catalog}"))
        for col, w in col_widths.items():
            if col in ("A", "B", "C", "D", "E", "F", "G"):
                ws2.column_dimensions[col].width = w

        row = 1
        written_procs = 0
        for object_id, proc_name, proc_desc in procedures:
            params = get_procedure_params(cursor, object_id)
            params_to_write = select_rows_to_write(missing_only, proc_desc, params, "desc")
            if params_to_write is None:
                continue  # 프로시저/파라미터 설명이 이미 다 채워져 있으면 통째로 건너뜀
            written_procs += 1
            row = write_proc_block(
                ws2, styles, row,
                system=inputs["system_name"], dbcat=catalog,
                proc_name=proc_name, desc=proc_desc, params=params_to_write
            )
        total_procs += written_procs

        # --- View Schema (카탈로그별 탭) ---
        ws3 = wb.create_sheet(sanitize_sheet_name(f"View Schema_{catalog}"))
        setup_spec_sheet_columns(ws3, col_widths, layout, has_logical=False)   # 뷰에는 논리명 열이 없다

        row = 1
        written_views = 0
        for object_id, view_name, view_desc in views:
            fields = get_table_columns(cursor, object_id)  # 뷰도 컬럼 조회 로직은 테이블과 동일
            if not missing_only and object_id in catalog_fks:   # 뷰도 테이블처럼 저장된 FK를 칸과 스냅샷에 채운다
                fk_fill = fill_fk_cells(fields, catalog_fks[object_id], fk_settings)
                fk_filled_entries += [(view_name, f["field_id"], f["fk"]) for f in fields if f.get("fk")]
                fk_stats["filled"] += fk_fill["filled"]
                fk_stats["problems"] += [(view_name,) + pr for pr in fk_fill["problems"]]
                fk_stats["stale"] += [(view_name,) + st for st in fk_fill["stale"]]
                fk_filled_tables.add(object_id)
            fields_to_write = select_rows_to_write(missing_only, view_desc, fields, "desc")
            if fields_to_write is None:
                continue  # 뷰/컬럼 설명이 이미 다 채워져 있으면 통째로 건너뜀 (구조요약 쿼리도 생략)
            summary = get_view_summary(cursor, object_id)
            written_views += 1
            row = write_view_block(
                ws3, styles, row,
                system=inputs["system_name"], dbcat=catalog,
                view_name=view_name, desc=view_desc, summary=summary, fields=fields_to_write,
                fk_enabled=layout["fk_enabled"], snapshot=layout["snapshot"]
            )
        total_views += written_views

        if not missing_only:
            # FK 요약은 테이블과 뷰를 모두 채운 뒤에 한다(이번 실행의 대상 객체에 뷰도 포함)
            report_fk_fill_mssql(catalog, catalog_fks, fk_stats, fk_filled_tables, {t[0] for t in tables} | {v[0] for v in views})
            # 부모 확인용 컬럼 목록(테이블 + 뷰): 다른 카탈로그가 이 카탈로그의 테이블/뷰를 부모로 가리킬 수 있으므로 FK 채움 여부와 상관없이 읽는다(읽기 전용 1회)
            cursor.execute(MSSQL_TABLE_COLUMNS_SQL)
            cols_by_table = {}
            for r_ in cursor.fetchall():
                cols_by_table.setdefault(r_.table_name, set()).add(r_.column_name)
            fk_columns_by_catalog[catalog] = cols_by_table
            fk_pending_checks.append((catalog, fk_filled_entries))

        scope_label = "설명/논리명 없는 항목만" if missing_only else "전체"
        print(f"  대상 테이블 {len(tables)}건 중 {written_tables}건({scope_label}), "
              f"프로시저 {len(procedures)}건 중 {written_procs}건({scope_label}), "
              f"뷰 {len(views)}건 중 {written_views}건({scope_label}) 기록됨.")

        conn.close()

    if fk_pending_checks and any(e for _, e in fk_pending_checks):
        print("\n=== FK 참조 확인 (이번 실행의 모든 카탈로그 기준) ===")
        run_deferred_fk_reference_checks(fk_pending_checks, fk_columns_by_catalog, fk_settings)

    year = datetime.datetime.now().year
    suffix = "_missing" if missing_only else ""
    filename = f"{sanitize_filename(inputs['system_name'])}_{year}{suffix}.xlsx"
    if not wb.sheetnames:   # 접속된 카탈로그가 하나도 없으면 시트가 없어 엑셀을 저장할 수 없다(예전에는 영문 예외로 끝남)
        report_error("접속에 성공한 카탈로그가 하나도 없어 명세서를 만들지 못했습니다. 위의 연결 실패 사유를 확인하세요", extra_lines=[f"요청한 카탈로그: {', '.join(catalogs)}"])
        return
    set_stage("엑셀 저장", file=filename)
    save_workbook_logged(wb, resolve_path(filename))

    print(f"\n완료: {filename} 생성됨. (전체 테이블 {total_tables}건 / 프로시저 {total_procs}건 / "
          f"뷰 {total_views}건, 카탈로그 {len(catalogs)}개)")


def run_generate_schema_mysql(inputs):
    """
    MySQL은 sys.extended_properties 같은 범용 메타데이터 저장소가 없어서,
    Schema_Description(JSON) 관리 테이블에서 설명을 읽어온다. 이 테이블이 아직
    없어도(최초 실행) 에러 없이 전부 공란으로 처리된다.
    """
    catalogs = inputs["catalogs"]  # 여기서는 MySQL 데이터베이스명 목록
    missing_only = inputs["missing_only"]
    layout = spec_layout(missing_only)   # 열 구성은 전체/설명 없는 항목만이 한 곳에서 정한다
    fk_settings = RUNTIME["fk"]  # collect_inputs에서 config.ini 기준으로 적용됨

    styles, col_widths = load_style_templates(RUNTIME["style_template_file"])

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    total_tables = 0
    total_procs = 0
    total_views = 0
    fk_pending_checks, fk_columns_by_catalog = [], {}   # 부모 확인은 모든 카탈로그를 읽은 뒤 한꺼번에(다른 카탈로그/뷰 부모를 경고하지 않기 위해)

    for database in catalogs:
        print(f"\n=== [{database}] 처리 중 (MySQL) ===")
        set_stage("접속", catalog=database)
        try:
            conn = connect_mysql(
                inputs["host"], inputs["port"], inputs["mysql_user"], inputs["mysql_password"], database,
            )
        except Exception as e:
            report_error(f"'{database}' 연결 실패", exc=e, catalog=database)
            continue

        cursor = conn.cursor()
        set_stage("조회", catalog=database)
        desc_map = load_schema_descriptions_mysql(cursor, database)

        tables = get_matching_tables_mysql(cursor, database, inputs["table_include_patterns"], inputs["table_exclude_patterns"])
        procedures = get_matching_procedures_mysql(cursor, database, inputs["proc_include_patterns"], inputs["proc_exclude_patterns"])
        views = get_matching_views_mysql(cursor, database, inputs["view_include_patterns"], inputs["view_exclude_patterns"])

        # 고아 데이터 판정용 전체 이름 목록(포함/제외 패턴과 무관하게 실제 DB에 있는 것 전부).
        # 이번 실행의 패턴에 안 걸려서 "안 본" 것과, 실제로 DB에서 사라진 "고아"를
        # 반드시 구분해야 하므로 이름만 패턴 없이(전체) 미리 조회해둔다.
        # 컬럼/파라미터 집합(live_items)은 아래 본문 루프에서 이미 조회한 값을 그대로
        # 재사용하고, 이번 실행 패턴에서 제외돼 본문 루프를 안 탄 나머지만 추가 조회한다
        # (조회 중복 방지 - 패턴을 안 걸어 전체 대상일 때는 추가 조회가 0건이 됨).
        all_table_names = get_matching_tables_mysql(cursor, database, [], [])
        all_view_names = get_matching_views_mysql(cursor, database, [], [])
        all_proc_names = get_matching_procedures_mysql(cursor, database, [], [])
        live_keys = (
            {(META_TYPE_TABLE, t) for t in all_table_names}
            | {(META_TYPE_VIEW, v) for v in all_view_names}
            | {(META_TYPE_PROCEDURE, p) for p in all_proc_names}
        )
        live_items = {}

        # --- Table Schema ---
        ws1 = wb.create_sheet(sanitize_sheet_name(f"Table Schema_{database}"))
        setup_spec_sheet_columns(ws1, col_widths, layout)

        fk_stats = {"filled": 0, "problems": [], "stale": []}   # 이번 실행에서 FK 칸을 채운 결과(카탈로그별)
        fk_seen_tables = set()
        fk_filled_entries = []   # 참조 대상 확인용: (자식 테이블, 자식 컬럼, 채운 FK 값)
        row = 1
        written_tables = 0
        for table_name in tables:
            fields = get_table_columns_mysql(cursor, database, table_name)
            live_items[(META_TYPE_TABLE, table_name)] = {f["field_id"] for f in fields}
            entry = desc_map.get((META_TYPE_TABLE, table_name), {})
            table_desc = entry.get(META_KEY_TABLE_DESC) or None
            col_desc_map = entry.get(META_KEY_COLUMNS, {}) or {}
            for f in fields:
                f["desc"] = col_desc_map.get(f["field_id"]) or None
            if not missing_only:   # 전체 생성(머리글 FK)만 FK를 채운다. '설명 없는 항목만'(머리글 FK(제외))은 FK를 읽지 않는다.
                fk_entry = desc_map.get((META_TYPE_FK, table_name), {})
                fk_fill = fill_fk_cells(fields, fk_entry.get(META_KEY_FKS, {}) if isinstance(fk_entry, dict) else {}, fk_settings)
                fk_stats["filled"] += fk_fill["filled"]
                fk_stats["problems"] += [(table_name,) + pr for pr in fk_fill["problems"]]
                fk_stats["stale"] += [(table_name,) + st for st in fk_fill["stale"]]
                fk_seen_tables.add(table_name)
                fk_filled_entries.extend((table_name, f["field_id"], f["fk"]) for f in fields if f.get("fk"))

            # 논리명은 TABLE 행 JSON의 logical_name / logical_columns에서 읽는다(두 문서가 같다)
            table_logical = entry.get(META_KEY_LOGICAL_NAME) or None
            logical_map = entry.get(META_KEY_LOGICAL_COLUMNS, {}) or {}
            for f in fields:
                f["logical"] = logical_map.get(f["field_id"]) or None
            fields_to_write = select_rows_to_write(missing_only, table_desc, fields, "desc", table_logical, check_logical=True)
            if fields_to_write is None:
                continue
            written_tables += 1
            row = write_table_block(
                ws1, styles, row,
                system=inputs["system_name"], dbcat=database,
                table_name=table_name, desc=table_desc, fields=fields_to_write,
                table_logical=table_logical, **layout
            )
        total_tables += written_tables

        # --- Procedure Schema ---
        ws2 = wb.create_sheet(sanitize_sheet_name(f"Procedure Schema_{database}"))
        for col, w in col_widths.items():
            if col in ("A", "B", "C", "D", "E", "F", "G"):
                ws2.column_dimensions[col].width = w

        row = 1
        written_procs = 0
        for proc_name in procedures:
            params = get_procedure_params_mysql(cursor, database, proc_name)
            live_items[(META_TYPE_PROCEDURE, proc_name)] = {p["param_id"] for p in params}
            entry = desc_map.get((META_TYPE_PROCEDURE, proc_name), {})
            proc_desc = entry.get(META_KEY_PROC_DESC) or None
            param_desc_map = entry.get(META_KEY_PARAMS, {}) or {}
            for p in params:
                p["desc"] = param_desc_map.get(p["param_id"]) or None

            params_to_write = select_rows_to_write(missing_only, proc_desc, params, "desc")
            if params_to_write is None:
                continue
            written_procs += 1
            row = write_proc_block(
                ws2, styles, row,
                system=inputs["system_name"], dbcat=database,
                proc_name=proc_name, desc=proc_desc, params=params_to_write
            )
        total_procs += written_procs

        # --- View Schema ---
        ws3 = wb.create_sheet(sanitize_sheet_name(f"View Schema_{database}"))
        setup_spec_sheet_columns(ws3, col_widths, layout, has_logical=False)   # 뷰에는 논리명 열이 없다

        row = 1
        written_views = 0
        for view_name in views:
            fields = get_table_columns_mysql(cursor, database, view_name)
            live_items[(META_TYPE_VIEW, view_name)] = {f["field_id"] for f in fields}
            entry = desc_map.get((META_TYPE_VIEW, view_name), {})
            view_desc = entry.get(META_KEY_VIEW_DESC) or None
            col_desc_map = entry.get(META_KEY_COLUMNS, {}) or {}
            for f in fields:
                f["desc"] = col_desc_map.get(f["field_id"]) or None
            if not missing_only:   # 뷰도 테이블처럼 저장된 FK를 칸과 스냅샷에 채운다(관리 테이블의 FK 행은 테이블/뷰가 같은 이름 공간)
                fk_entry = desc_map.get((META_TYPE_FK, view_name), {})
                fk_fill = fill_fk_cells(fields, fk_entry.get(META_KEY_FKS, {}) if isinstance(fk_entry, dict) else {}, fk_settings)
                fk_stats["filled"] += fk_fill["filled"]
                fk_stats["problems"] += [(view_name,) + pr for pr in fk_fill["problems"]]
                fk_stats["stale"] += [(view_name,) + st for st in fk_fill["stale"]]
                fk_seen_tables.add(view_name)
                fk_filled_entries.extend((view_name, f["field_id"], f["fk"]) for f in fields if f.get("fk"))

            fields_to_write = select_rows_to_write(missing_only, view_desc, fields, "desc")
            if fields_to_write is None:
                continue
            summary = get_view_summary_mysql(cursor, database, view_name)
            written_views += 1
            row = write_view_block(
                ws3, styles, row,
                system=inputs["system_name"], dbcat=database,
                view_name=view_name, desc=view_desc, summary=summary, fields=fields_to_write,
                fk_enabled=layout["fk_enabled"], snapshot=layout["snapshot"]
            )
        total_views += written_views

        if not missing_only:
            # FK 요약은 테이블과 뷰를 모두 채운 뒤에 한다(실제 DB에 있는 이름 = 테이블 + 뷰)
            report_fk_fill(database, desc_map, fk_stats, fk_seen_tables, list(all_table_names) + list(all_view_names))
            # 부모 확인용 컬럼 목록(테이블 + 뷰): 다른 카탈로그가 이 카탈로그의 테이블/뷰를 부모로 가리킬 수 있으므로 FK 채움 여부와 상관없이 읽는다(읽기 전용 1회)
            cursor.execute("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = %s", [database])
            cols_by_table = {}
            for r_ in cursor.fetchall():
                r_ = list(r_.values()) if isinstance(r_, dict) else list(r_)
                cols_by_table.setdefault(r_[0], set()).add(r_[1])
            fk_columns_by_catalog[database] = cols_by_table
            fk_pending_checks.append((database, fk_filled_entries))

        scope_label = "설명/논리명 없는 항목만" if missing_only else "전체"
        print(f"  대상 테이블 {len(tables)}건 중 {written_tables}건({scope_label}), "
              f"프로시저 {len(procedures)}건 중 {written_procs}건({scope_label}), "
              f"뷰 {len(views)}건 중 {written_views}건({scope_label}) 기록됨.")

        # --- 고아 데이터(Schema_Description에는 있는데 실제 DB엔 없는 것) 정리 SQL ---
        # 이번 실행의 패턴에서 제외돼 위 본문 루프를 안 탄 객체는 live_items에 아직 없으므로,
        # 그런 것만 추가로 조회해 채운다 (전체 대상일 때는 이 보충 조회가 0건).
        for t in all_table_names:
            key = (META_TYPE_TABLE, t)
            if key not in live_items:
                live_items[key] = {f["field_id"] for f in get_table_columns_mysql(cursor, database, t)}
        for v in all_view_names:
            key = (META_TYPE_VIEW, v)
            if key not in live_items:
                live_items[key] = {f["field_id"] for f in get_table_columns_mysql(cursor, database, v)}
        for p in all_proc_names:
            key = (META_TYPE_PROCEDURE, p)
            if key not in live_items:
                live_items[key] = {pr["param_id"] for pr in get_procedure_params_mysql(cursor, database, p)}

        orphan_objects, orphan_items = find_mysql_orphans(desc_map, live_keys, live_items)
        # FK 고아: '설명 없는 항목만'(FK 제외) 문서를 만드는 실행에서는 FK를 건드리지 않으므로 판정하지도 않는다.
        orphan_fk_tables, orphan_fk_columns = ([], [])
        if not missing_only:
            # FK 행의 자식은 테이블 또는 뷰다(둘은 한 DB 안에서 같은 이름 공간). 뷰를 빼면 뷰의 FK 행이 '자식이 DB에 없음'으로 오판되어 정리 SQL이 지운다.
            fk_live_columns = {t: live_items.get((META_TYPE_TABLE, t), set()) for t in all_table_names}
            fk_live_columns.update({v: live_items.get((META_TYPE_VIEW, v), set()) for v in all_view_names})
            orphan_fk_tables, orphan_fk_columns = find_mysql_fk_orphans(desc_map, list(all_table_names) + list(all_view_names), fk_live_columns)
        if orphan_objects or orphan_items or orphan_fk_tables or orphan_fk_columns:
            cleanup_name = f"{sanitize_filename(inputs['system_name'])}_{database}_orphan_cleanup.sql"
            cleanup_path = resolve_path(cleanup_name)
            try:
                cleanup_sql = build_mysql_orphan_cleanup_sql(database, orphan_objects, orphan_items, orphan_fk_tables, orphan_fk_columns)
                ok, violations = write_sql_file_checked(cleanup_path, cleanup_sql, "mysql", fk_settings["property_name"])
            except UnsafeIdentifier as e:
                ok, violations = False, [str(e)]
            append_del_log(database, orphan_objects, orphan_items, orphan_fk_tables, orphan_fk_columns)  # 발견 이력은 파일 생성 여부와 무관하게 항상 기록
            fk_part = f" / FK {len(orphan_fk_tables)}개 테이블, {len(orphan_fk_columns)}개 컬럼" if (orphan_fk_tables or orphan_fk_columns) else ""
            if ok:
                print(f"  [알림] 고아 데이터 {len(orphan_objects)}개 객체 / {len(orphan_items)}개 항목{fk_part} 발견 "
                      f"-> 정리 SQL 생성됨: {cleanup_name} (검토 후 직접 실행하세요)")
            else:
                print(f"  [알림] 고아 데이터 {len(orphan_objects)}개 객체 / {len(orphan_items)}개 항목{fk_part} 발견")
                report_blocked_sql(cleanup_name, cleanup_path, violations)
            print(f"  -> {RUNTIME['del_log_file']}에도 이력 기록됨")

        conn.close()

    if fk_pending_checks and any(e for _, e in fk_pending_checks):
        print("\n=== FK 참조 확인 (이번 실행의 모든 데이터베이스 기준) ===")
        run_deferred_fk_reference_checks(fk_pending_checks, fk_columns_by_catalog, fk_settings)

    year = datetime.datetime.now().year
    suffix = "_missing" if missing_only else ""
    filename = f"{sanitize_filename(inputs['system_name'])}_{year}{suffix}.xlsx"
    if not wb.sheetnames:   # 접속된 데이터베이스가 하나도 없으면 시트가 없어 엑셀을 저장할 수 없다(예전에는 영문 예외로 끝남)
        report_error("접속에 성공한 데이터베이스가 하나도 없어 명세서를 만들지 못했습니다. 위의 연결 실패 사유를 확인하세요", extra_lines=[f"요청한 데이터베이스: {', '.join(catalogs)}"])
        return
    set_stage("엑셀 저장", file=filename)
    save_workbook_logged(wb, resolve_path(filename))

    print(f"\n완료: {filename} 생성됨. (전체 테이블 {total_tables}건 / 프로시저 {total_procs}건 / "
          f"뷰 {total_views}건, 데이터베이스 {len(catalogs)}개)")


# =========================================================
# 5. 역방향: 명세서(Excel) -> 설명 반영 SQL 생성
#    물리적 구조는 절대 건드리지 않고, MS_Description(Extended Property)만
#    추가/갱신하는 SQL 스크립트를 "생성"만 한다 (실행은 사용자가 직접 검토 후 진행).
# =========================================================

def is_blank_row(values):
    return all(v is None or (isinstance(v, str) and v.strip() == "") for v in values)


def split_blocks(ws, max_col=LOGICAL_SNAPSHOT_COLUMN):
    """
    시트를 블록 단위로 분리한다.
    블록 시작 기준은 '완전히 빈 행'이 아니라 1번 컬럼 값이 정확히 "System"인 행이다.
    (생성 시 항상 각 블록의 첫 행이 "System" 라벨이므로 이 마커는 신뢰 가능)
    이렇게 하면 사용자가 가독성을 위해 블록 "안쪽"에 빈 행을 끼워 넣어도
    (예: 필드가 많은 테이블에서 그룹 구분용 빈 행) 그 뒤 데이터가 유실되지 않는다.
    블록의 끝은 다음 "System" 행 직전, 또는 시트 끝이다.
    max_col은 읽을 마지막 열 번호다. 기존 열(A~I, FK 스냅샷까지)과 논리명 열(J), 논리명 스냅샷 열(K)까지 읽는다.
    열이 더 적은 예전 문서는 모자란 칸이 빈 값(None)으로 읽힌다.
    """
    blocks = []
    current = None
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=max_col):
        values = [c.value for c in row]
        is_marker = values[0] == "System"
        if is_marker:
            if current is not None:
                blocks.append(current)
            current = []
        if current is None:
            # 첫 "System" 마커를 만나기 전의 행(있을 수 없지만 방어적으로) 무시
            continue
        current.append(values)
    if current is not None:
        blocks.append(current)
    return blocks


def read_view_schema_blocks(ws):
    """
    View Schema 시트 블록 파싱. Table Schema와 레이아웃이 동일하되,
    label_row2(View Name/Description) 다음에 "구조 요약(참고용)" 행이 하나 더 있어서
    데이터 행 시작 인덱스가 block[4:] 부터다 (Table Schema는 block[3:]).
    구조 요약 행 자체는 참고용일 뿐이라 여기서 완전히 무시한다 (SQL로 만들지 않음).
    반환: [{"dbcat":..., "view_name":..., "view_desc":..., "fields":[(field_id, field_desc), ...],
            "fk_rows":[(field_id, FK 칸 값), ...], "fk_enabled": FK 열 머리글이 'FK'인지,
            "has_snapshot": 스냅샷 열이 있는지, "snapshot_rows":[(field_id, 스냅샷 값), ...]}, ...]
    """
    results = []
    for block in split_blocks(ws):
        if len(block) < 4:
            continue
        label_row1 = block[0]
        label_row2 = block[1]
        header_row = block[3]   # [Field ID, PK, Null, Type, Length, Default, FK | FK(제외), Field Description] (구조 요약 행 다음)
        data_rows = block[4:]
        # 테이블 블록과 같은 규칙: 머리글이 'FK'인 블록만 FK를 처리하고, 스냅샷 열은 머리글에서 이름으로 찾는다.
        fk_header = header_row[6] if len(header_row) > 6 and header_row[6] is not None else ""
        fk_enabled = str(fk_header).strip().upper() == FK_HEADER_ENABLED
        snap_idx = next((i for i, v in enumerate(header_row) if v is not None and str(v).strip() == FK_SNAPSHOT_HEADER), None)
        has_snapshot = fk_enabled and snap_idx is not None

        dbcat = label_row1[6] if len(label_row1) > 6 else None
        view_name = label_row2[1] if len(label_row2) > 1 else None
        view_desc = label_row2[6] if len(label_row2) > 6 else None

        fields = []
        fk_rows = []   # [(field_id, FK 칸 원본 값), ...] - 뷰도 테이블처럼 FK를 관리한다
        snapshot_rows = []
        for r in data_rows:
            field_id = r[0] if len(r) > 0 else None
            field_desc = r[7] if len(r) > 7 else None
            fk_cell = r[6] if len(r) > 6 else None
            if field_id:
                fields.append((field_id, field_desc))
                fk_rows.append((field_id, fk_cell))
                if has_snapshot:
                    snapshot_rows.append((field_id, r[snap_idx] if len(r) > snap_idx else None))

        if view_name:
            results.append({
                "dbcat": dbcat, "view_name": view_name,
                "view_desc": view_desc, "fields": fields, "fk_rows": fk_rows,
                "fk_enabled": fk_enabled, "has_snapshot": has_snapshot, "snapshot_rows": snapshot_rows,
            })
    return results


def read_table_schema_blocks(ws):
    """
    Table Schema 시트 블록 파싱.
    반환: [{"dbcat":..., "table_name":..., "table_desc":..., "fields":[(field_id, field_desc), ...],
            "fk_rows":[(field_id, FK 칸 값), ...], "fk_enabled": FK 열 머리글이 'FK'인지,
            "has_snapshot": 스냅샷 열이 있는지, "snapshot_rows":[(field_id, 스냅샷 값), ...],
             "has_logical": 논리명 열이 있는지, "has_logical_snapshot": 논리명 스냅샷 열이 있는지,
             "table_logical"/"table_logical_snapshot": 테이블 논리명 칸/스냅샷, "logical_rows":[(field_id, 논리명, 스냅샷 또는 None), ...]}, ...]
    """
    results = []
    for block in split_blocks(ws):
        if len(block) < 3:
            continue
        label_row1 = block[0]   # [System, 값, None,None,None, DB Category, 값, None]
        label_row2 = block[1]   # [Table Name, 값, None,None,None, Descriptoin, 값, None]
        header_row = block[2]   # [Field ID, PK, Null, Type, Length, Default, FK | FK(제외), Field Description]
        data_rows = block[3:]
        fk_header = header_row[6] if len(header_row) > 6 and header_row[6] is not None else ""
        fk_enabled = str(fk_header).strip().upper() == FK_HEADER_ENABLED  # 'FK(제외)'나 그 밖의 값이면 FK를 처리하지 않는다
        # 스냅샷 열은 머리글 행에서 이름으로 찾는다(열이 지워지면 스냅샷이 없는 블록으로 보고 아무것도 지우지 않는다).
        snap_idx = next((i for i, v in enumerate(header_row) if v is not None and str(v).strip() == FK_SNAPSHOT_HEADER), None)
        has_snapshot = fk_enabled and snap_idx is not None
        # 논리명 열도 머리글 이름으로 찾는다. 열이 없는 예전 문서는 논리명을 처리하지 않고(DB의 기존 논리명도 건드리지 않음),
        # 열은 있는데 스냅샷 열이 지워졌으면 저장만 하고 삭제는 하지 않는다.
        logical_idx = next((i for i, v in enumerate(header_row) if v is not None and str(v).strip() == LOGICAL_NAME_HEADER), None)
        logical_snap_idx = next((i for i, v in enumerate(header_row) if v is not None and str(v).strip() == LOGICAL_SNAPSHOT_HEADER), None)
        has_logical = logical_idx is not None
        has_logical_snapshot = has_logical and logical_snap_idx is not None

        dbcat = label_row1[6] if len(label_row1) > 6 else None
        table_name = label_row2[1] if len(label_row2) > 1 else None
        table_desc = label_row2[6] if len(label_row2) > 6 else None
        table_logical = label_row2[logical_idx] if has_logical and len(label_row2) > logical_idx else None
        table_logical_snapshot = label_row2[logical_snap_idx] if has_logical_snapshot and len(label_row2) > logical_snap_idx else None

        fields = []
        fk_rows = []   # [(field_id, FK 칸 원본 값), ...] - FK 칸은 설명과 별개로 읽는다
        snapshot_rows = []   # [(field_id, 스냅샷 값), ...] - 스냅샷이 있는 블록만
        logical_rows = []    # [(field_id, 논리명 칸 값, 논리명 스냅샷 값 또는 None), ...] - 논리명 열이 있는 블록만
        for r in data_rows:
            field_id = r[0] if len(r) > 0 else None
            field_desc = r[7] if len(r) > 7 else None
            fk_cell = r[6] if len(r) > 6 else None
            if field_id:
                fields.append((field_id, field_desc))
                fk_rows.append((field_id, fk_cell))
                if has_snapshot:
                    snapshot_rows.append((field_id, r[snap_idx] if len(r) > snap_idx else None))
                if has_logical:
                    logical_rows.append((field_id, r[logical_idx] if len(r) > logical_idx else None,
                                         (r[logical_snap_idx] if len(r) > logical_snap_idx else None) if has_logical_snapshot else None))

        if table_name:
            results.append({
                "dbcat": dbcat, "table_name": table_name,
                "table_desc": table_desc, "fields": fields, "fk_rows": fk_rows, "fk_enabled": fk_enabled,
                "has_snapshot": has_snapshot, "snapshot_rows": snapshot_rows,
                "has_logical": has_logical, "has_logical_snapshot": has_logical_snapshot,
                "table_logical": table_logical, "table_logical_snapshot": table_logical_snapshot, "logical_rows": logical_rows,
            })
    return results


def read_procedure_schema_blocks(ws):
    """
    Procedure Schema 시트 블록 파싱 (7열 레이아웃: Param Description은 7번째 컬럼/인덱스 6).
    반환: [{"dbcat":..., "proc_name":..., "proc_desc":..., "params":[(param_id, param_desc), ...]}, ...]
    """
    results = []
    for block in split_blocks(ws):
        if len(block) < 3:
            continue
        label_row1 = block[0]
        label_row2 = block[1]
        data_rows = block[3:]

        dbcat = label_row1[6] if len(label_row1) > 6 else None
        proc_name = label_row2[1] if len(label_row2) > 1 else None
        proc_desc = label_row2[6] if len(label_row2) > 6 else None

        params = []
        for r in data_rows:
            param_id = r[0] if len(r) > 0 else None
            param_desc = r[6] if len(r) > 6 else None
            if param_id:
                params.append((param_id, param_desc))

        if proc_name:
            results.append({
                "dbcat": dbcat, "proc_name": proc_name,
                "proc_desc": proc_desc, "params": params,
            })
    return results


def sql_comment(text):
    """
    SQL '--' 주석 안에 넣을 동적 텍스트(객체명/컬럼명/DB명)를 한 줄로 만든다.
    이름에 줄바꿈 문자가 있으면 주석이 그 줄에서 끝나고 다음 줄이 실제 SQL 코드가 되어버린다
    (주석을 탈출). 줄바꿈 계열 문자를 전부 공백으로 바꿔서 이를 막는다.
    """
    return re.sub(r"[\r\n\v\f\x85\u2028\u2029]+", " ", str(text))


class UnsafeIdentifier(ValueError):
    """USE `이름` 에 넣기에 안전하지 않은 이름."""


def sql_escape(text):
    """MS SQL Server 문자열 리터럴용 (작은따옴표만 두 번). MySQL은 역슬래시도 이스케이프해야 하므로 mysql_escape를 쓴다."""
    return str(text).replace("'", "''")


def mssql_bracket_ident(name):
    """
    MS SQL 대괄호 식별자 [이름]. 이름 안의 ']'는 규칙대로 ']]'로 이스케이프한다.
    줄바꿈/탭/제어 문자, 작은따옴표(')가 있거나 빈 이름이면 거부한다. 제어 문자는 USE 문장 구조가 바뀌거나 주석을 탈출하는 것을
    막기 위해, 작은따옴표는 대괄호 식별자 안의 따옴표를 문자열의 시작으로 읽는 문장 분리기/안전장치가 있어 SQL이 잘못 나뉘는 것을
    막기 위해 거부한다(MySQL 쪽 mysql_ident와 같은 기준). 거부하면 그 카탈로그만 만들지 않는다(UnsafeIdentifier).
    """
    text = str(name)
    bad = sorted({ch for ch in text if ord(ch) < 32 or ch in "\x7f'"})
    if not text.strip() or bad:
        shown = "".join(repr(ch)[1:-1] for ch in bad) or "(빈 이름)"
        raise UnsafeIdentifier(f"카탈로그 이름 {text!r}에 안전하지 않은 글자({shown})가 있어 USE 문장을 만들 수 없음")
    return text.replace("]", "]]")


def has_value(text):
    return text is not None and str(text).strip() != ""


def gen_ext_prop_sql(schema, level1type, level1name, value,
                      level2type=None, level2name=None, minor_id_expr="0", prop_name="MS_Description"):
    """
    지정 객체(테이블/프로시저/컬럼/파라미터)에 대해 Extended Property(기본 MS_Description,
    FK는 prop_name에 config의 FK 속성 이름)를 있으면 UPDATE, 없으면 ADD 하는 멱등(idempotent) SQL 블록 생성.
    prop_name은 호출한 쪽이 검증한 식별자(get_fk_settings)만 넘긴다.
    minor_id_expr 는 런타임에 SQL Server가 직접 계산하도록 표현식으로 전달
    (Python 쪽에서 실제 column_id/parameter_id 숫자를 알 필요 없음).
    """
    val_escaped = sql_escape(value)
    prop_escaped = sql_escape(prop_name)
    level1name_escaped = sql_escape(level1name)
    level2_clause = ""
    if level2type:
        level2_clause = (
            f",\n        @level2type = N'{level2type}', "
            f"@level2name = N'{sql_escape(level2name)}'"
        )

    return "\n".join([
        "IF NOT EXISTS (",
        "    SELECT 1 FROM sys.extended_properties ep",
        f"    WHERE ep.major_id = OBJECT_ID(N'{schema}.{level1name_escaped}')",
        f"      AND ep.minor_id = {minor_id_expr}",
        f"      AND ep.name = N'{prop_escaped}'",
        ")",
        "BEGIN",
        "    EXEC sp_addextendedproperty",
        f"        @name = N'{prop_escaped}', @value = N'{val_escaped}',",
        f"        @level0type = N'SCHEMA', @level0name = N'{schema}',",
        f"        @level1type = N'{level1type}', @level1name = N'{level1name_escaped}'{level2_clause};",
        "END",
        "ELSE",
        "BEGIN",
        "    EXEC sp_updateextendedproperty",
        f"        @name = N'{prop_escaped}', @value = N'{val_escaped}',",
        f"        @level0type = N'SCHEMA', @level0name = N'{schema}',",
        f"        @level1type = N'{level1type}', @level1name = N'{level1name_escaped}'{level2_clause};",
        "END",
        "GO",
        "",
    ])


def build_description_sql_mysql(table_blocks, proc_blocks, view_blocks, fk_result=None, skipped=None, logical_result=None):
    """
    MySQL용: Schema_Description(JSON)에 대한 INSERT ... ON DUPLICATE KEY UPDATE 생성.
    JSON_MERGE_PATCH로 항목별 키만 부분 갱신하므로, 재접속/병합 없이 완전 오프라인으로
    안전하게(다른 항목 유실 없이) 생성된다.
    반환: {database_name: sql_text}
    skipped: 안전하지 않은 DB 이름 때문에 건너뛴 카탈로그를 (이름, 사유)로 담을 리스트(없으면 조용히 건너뜀).
    """
    by_db = {}

    def get_bucket(database):
        key = database or "(알수없음)"
        if key not in by_db:
            by_db[key] = []
        return by_db[key]

    for blk in table_blocks:
        sql_text = build_mysql_upsert_sql(
            blk["dbcat"], META_TYPE_TABLE, blk["table_name"],
            META_KEY_TABLE_DESC, blk["table_desc"],
            blk["fields"], META_KEY_COLUMNS,
        )
        if sql_text:
            bucket = get_bucket(blk["dbcat"])
            bucket.append(f"-- TABLE: {sql_comment(blk['table_name'])}")
            bucket.append(sql_text)

    for blk in view_blocks:
        sql_text = build_mysql_upsert_sql(
            blk["dbcat"], META_TYPE_VIEW, blk["view_name"],
            META_KEY_VIEW_DESC, blk[META_KEY_VIEW_DESC],
            blk["fields"], META_KEY_COLUMNS,
        )
        if sql_text:
            bucket = get_bucket(blk["dbcat"])
            bucket.append(f"-- VIEW: {sql_comment(blk['view_name'])}")
            bucket.append(sql_text)

    for blk in proc_blocks:
        sql_text = build_mysql_upsert_sql(
            blk["dbcat"], META_TYPE_PROCEDURE, blk["proc_name"],
            META_KEY_PROC_DESC, blk[META_KEY_PROC_DESC],
            blk[META_KEY_PARAMS], META_KEY_PARAMS,
        )
        if sql_text:
            bucket = get_bucket(blk["dbcat"])
            bucket.append(f"-- PROCEDURE: {sql_comment(blk['proc_name'])}")
            bucket.append(sql_text)

    # 논리 FK 메타데이터: FK 열 머리글이 'FK'인 문서에서 오류 없이 읽힌 테이블만 저장한다 (설명과는 별개의 행).
    # fk_result가 None이면(FK 검사를 못 했으면) FK는 저장하지 않는다.
    if fk_result:
        for (cat, table), info in sorted(fk_result["tables"].items()):
            if info["excluded"]:
                continue
            fk_sql = build_mysql_fk_upsert_sql(cat, table, info["cells"]) if info["relationships"] else None
            if fk_sql:
                bucket = get_bucket(cat)
                bucket.append(f"-- FK: {sql_comment(table)} (논리 FK 정보 저장, 물리 FK 아님)")
                bucket.append(fk_sql)
            del_sql = build_mysql_fk_delete_sql(cat, table, info.get("deletions", {}))
            if del_sql:   # 칸을 비운 FK 삭제: 저장 값이 스냅샷과 같을 때만(조건부), 관리 테이블의 FK 행만 대상
                bucket = get_bucket(cat)
                bucket.append(f"-- FK 삭제: {sql_comment(table)} - 칸을 비운 컬럼 {', '.join(sql_comment(c) for c in info['deletions'])} "
                              f"(현재 저장 값이 문서를 뽑은 시점의 값과 같을 때만 삭제, 업무 테이블/설명은 건드리지 않음)")
                bucket.append(del_sql)

    # 논리명: 설명과 같은 TABLE 행의 JSON(logical_name / logical_columns)에 저장. 바뀐 칸만 저장하고, 칸을 비운 것은 현재 값이 스냅샷과 같을 때만 삭제한다.
    if logical_result:
        for (cat, table), info in sorted(logical_result["tables"].items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
            save_sql = build_mysql_logical_upsert_sql(cat, table, info["table_save"], info["col_saves"])
            if save_sql:
                bucket = get_bucket(cat)
                bucket.append(f"-- 논리명: {sql_comment(table)} (설명과 별개의 키로 저장)")
                bucket.append(save_sql)
            del_sql = build_mysql_logical_delete_sql(cat, table, info["table_delete"], info["col_deletes"])
            if del_sql:
                bucket = get_bucket(cat)
                bucket.append(f"-- 논리명 삭제: {sql_comment(table)} - 칸을 비운 항목 (현재 저장 값이 문서를 뽑은 시점의 값과 같을 때만 삭제, 설명은 건드리지 않음)")
                bucket.append(del_sql)

    output = {}
    for database, statements in by_db.items():
        if not statements:
            continue
        try:
            use_name = mysql_ident(database)
        except UnsafeIdentifier as e:
            # 이 카탈로그만 건너뛴다 (다른 카탈로그는 정상 생성). 사유는 skipped에 담아 호출한 쪽이 알린다.
            if skipped is not None:
                skipped.append((database, str(e)))
            continue
        header = [
            f"-- {sql_comment(database)} 설명(Description) 반영 SQL (MySQL) - 자동 생성",
            "-- 실제 테이블/뷰/프로시저의 물리적 정의는 전혀 건드리지 않으며,",
            f"-- 별도 관리 테이블 {RUNTIME['mysql_meta_table']}(JSON)에만 기록합니다.",
            "-- JSON_MERGE_PATCH로 해당 항목만 부분 갱신되어, 이미 저장된 다른 설명은 보존됩니다. (JSON_MERGE_PATCH를 지원하는 MySQL 5.7/8.0 또는 MariaDB 필요)",
            "-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.",
            "",
            *MYSQL_SESSION_PREAMBLE,
            "",
            f"USE `{use_name}`;",
            "",
            schema_description_ddl(RUNTIME["mysql_meta_table"]) + ";",
            "",
        ]
        output[database] = "\n".join(header + statements)

    return output


def gen_ext_prop_drop_sql(schema, level1type, level1name, level2type, level2name, minor_id_expr, prop_name, expected_value):
    # level2type이 None이면 테이블(객체 자체)의 속성을 지운다(minor_id_expr은 "0").
    """
    컬럼의 확장 속성(FK 속성)을 '현재 값이 expected_value와 정확히 같을 때만' 지우는 SQL 블록 (멱등: 이미 없으면 아무 일도 하지 않는다).
    - 값 비교는 Latin1_General_BIN2(대소문자/악센트까지 정확히)로 한다. 문서를 뽑은 뒤 다른 사람이 값을 바꿨으면 지우지 않는다.
    - 지우는 대상은 지정한 이름의 확장 속성 하나뿐이다(테이블/컬럼 정의, MS_Description은 건드리지 않는다).
    prop_name은 호출한 쪽이 검증한 식별자(get_fk_settings)만 넘긴다.
    """
    prop_escaped = sql_escape(prop_name)
    val_escaped = sql_escape(expected_value)
    level1name_escaped = sql_escape(level1name)
    level2_clause = ""
    if level2type:
        level2_clause = f",\n        @level2type = N'{level2type}', @level2name = N'{sql_escape(level2name)}'"
    return "\n".join([
        "IF EXISTS (",
        "    SELECT 1 FROM sys.extended_properties ep",
        f"    WHERE ep.major_id = OBJECT_ID(N'{schema}.{level1name_escaped}')",
        f"      AND ep.minor_id = {minor_id_expr}",
        f"      AND ep.name = N'{prop_escaped}'",
        f"      AND CAST(ep.value AS nvarchar(4000)) COLLATE Latin1_General_BIN2 = N'{val_escaped}' COLLATE Latin1_General_BIN2",
        ")",
        "BEGIN",
        "    EXEC sp_dropextendedproperty",
        f"        @name = N'{prop_escaped}',",
        f"        @level0type = N'SCHEMA', @level0name = N'{schema}',",
        f"        @level1type = N'{level1type}', @level1name = N'{level1name_escaped}'{level2_clause};",
        "END",
        "GO",
        "",
    ])


def gen_ext_prop_sql_listfn(schema, level1type, level1name, value, level2type=None, level2name=None, prop_name="MS_Description"):
    """
    확장 속성을 '있으면 UPDATE, 없으면 ADD' 하는 멱등 SQL 블록. gen_ext_prop_sql과 달리 존재 확인을 sys.extended_properties의
    class/major_id/minor_id에 맞춰 직접 조회하지 않고 sys.fn_listextendedproperty(수준 이름을 문자열로 받는 공식 함수)로 한다.
    사용자 지정 테이블 형식(TYPE / TABLE_TYPE)은 확장 속성이 저장되는 class가 일반 테이블과 달라서, class 가정에 의존하지 않기 위함이다.
    실서버 확인(SQL Server 2022): 형식 자체는 level1type = TYPE, 형식 컬럼은 TYPE + COLUMN이 추가/읽기 모두 된다.
    TABLE_TYPE은 단독이든 COLUMN과 함께든 오류 15600(잘못된 매개 변수나 옵션)이라 쓰지 않는다.
    """
    prop = sql_escape(prop_name)
    v = sql_escape(value)
    l1 = sql_escape(level1name)
    level2_list = f", N'{level2type}', N'{sql_escape(level2name)}'" if level2type else ", NULL, NULL"
    level2_args = (f",\n        @level2type = N'{level2type}', @level2name = N'{sql_escape(level2name)}'" if level2type else "")
    call = (f"        @name = N'{prop}', @value = N'{v}',\n"
            f"        @level0type = N'SCHEMA', @level0name = N'{schema}',\n"
            f"        @level1type = N'{level1type}', @level1name = N'{l1}'{level2_args};")
    return "\n".join([
        "IF NOT EXISTS (",
        f"    SELECT 1 FROM sys.fn_listextendedproperty(N'{prop}', N'SCHEMA', N'{schema}', N'{level1type}', N'{l1}'{level2_list})",
        ")",
        "BEGIN",
        "    EXEC sp_addextendedproperty",
        call,
        "END",
        "ELSE",
        "BEGIN",
        "    EXEC sp_updateextendedproperty",
        call,
        "END",
        "GO",
        "",
    ])


def build_table_type_sql(type_blocks, schema=None):
    """
    사용자 지정 테이블 형식의 설명(형식 자체, 컬럼)을 확장 속성(MS_Description)으로 저장하는 SQL. MS SQL 전용.
    형식 자체를 만들거나 바꾸지 않고(CREATE TYPE/DROP TYPE는 안전장치가 차단), 설명만 붙인다. FK는 다루지 않는다.
    반환: {카탈로그: {"sql": [구문...]}} 형태가 아니라, build_description_sql이 이어 붙일 수 있게 {카탈로그: [구문...]}.
    """
    schema = schema or RUNTIME["mssql_schema"]
    by_catalog = {}
    for blk in type_blocks:
        catalog = blk["dbcat"] or "(알수없음)"
        bucket = by_catalog.setdefault(catalog, [])
        name = blk["table_name"]
        if has_value(blk["table_desc"]):
            bucket.append(f"-- TABLE TYPE: {sql_comment(name)}")
            bucket.append(gen_ext_prop_sql_listfn(schema, "TYPE", name, str(blk["table_desc"])))
        for field_id, field_desc in blk["fields"]:
            if has_value(field_desc):
                bucket.append(f"-- TABLE TYPE COLUMN: {sql_comment(name)}.{sql_comment(field_id)}")
                bucket.append(gen_ext_prop_sql_listfn(schema, "TYPE", name, str(field_desc), "COLUMN", str(field_id)))
    return by_catalog


def _logical_text(value):
    """논리명 칸 값을 비교/저장용 문자열로 만든다(앞뒤 공백 제거, 숫자로 읽힌 값도 문자열). 비어 있으면 빈 문자열."""
    return "" if value is None else str(value).strip()


def collect_logical_from_blocks(table_blocks):
    """
    명세서의 논리명 칸을 저장/삭제할 일로 바꾼다(FK의 스냅샷 방식과 같다). 논리명 열이 없는 블록(예전 문서)은 아무것도 하지 않는다.
    칸 하나마다: 값이 있으면 - 스냅샷 열이 있고 값이 같으면 건너뛰고(바뀐 칸만 쓴다), 다르거나 스냅샷 열이 없으면 저장.
                 값이 없으면 - 스냅샷 열이 있고 스냅샷에 값이 있으면 '현재 DB 값이 스냅샷과 같을 때만' 삭제, 아니면 아무것도 안 함.
    글자 수가 LOGICAL_NAME_MAX_CHARS를 넘는 칸은 저장하지 않고 problems에 담는다.
    반환: {"tables": {(카탈로그, 테이블): {"table_save": 값|None, "table_delete": 스냅샷|None, "col_saves": {컬럼: 값}, "col_deletes": {컬럼: 스냅샷}}},
           "saved": 저장 건수, "deleted": 삭제 건수, "problems": [(테이블, 컬럼 또는 None, 사유)]}  - 할 일이 있는 테이블만 담는다
    """
    result = {"tables": {}, "saved": 0, "deleted": 0, "problems": []}
    for blk in table_blocks:
        if not blk.get("has_logical"):
            continue
        has_snap = bool(blk.get("has_logical_snapshot"))
        table = blk["table_name"]
        info = {"table_save": None, "table_delete": None, "col_saves": {}, "col_deletes": {}}

        def decide(value, snapshot, column):
            v, snap = _logical_text(value), _logical_text(snapshot)
            if v:
                if len(v) > LOGICAL_NAME_MAX_CHARS:
                    result["problems"].append((table, column, f"논리명이 {LOGICAL_NAME_MAX_CHARS}자를 넘어 저장하지 않음({len(v)}자)"))
                    return None, None
                if has_snap and v == snap:
                    return None, None
                return v, None
            if has_snap and snap:
                return None, snap
            return None, None

        save, delete = decide(blk.get("table_logical"), blk.get("table_logical_snapshot"), None)
        info["table_save"], info["table_delete"] = save, delete
        for field_id, value, snapshot in blk.get("logical_rows", []):
            save, delete = decide(value, snapshot, field_id)
            if save is not None:
                info["col_saves"][field_id] = save
            if delete is not None:
                info["col_deletes"][field_id] = delete
        n_save = (1 if info["table_save"] is not None else 0) + len(info["col_saves"])
        n_del = (1 if info["table_delete"] is not None else 0) + len(info["col_deletes"])
        if n_save or n_del:
            result["tables"][(blk["dbcat"], table)] = info
            result["saved"] += n_save
            result["deleted"] += n_del
    return result


def report_logical_check(result, input_file):
    """논리명 처리 결과를 화면에 요약한다. 처리할 것도 문제도 없으면 아무것도 출력하지 않는다."""
    if not result or (not result["tables"] and not result["problems"]):
        return
    print(f"\n[논리명] {input_file}: 저장 {result['saved']}건, 삭제 {result['deleted']}건 ({len(result['tables'])}개 테이블)")
    for table, column, reason in result["problems"]:
        print(f"  [논리명 건너뜀] {table}" + (f".{column}" if column else "") + f": {reason}")
        log_warning(f"논리명 칸을 건너뜀: {reason}", table=table, column=column)


def build_description_sql(table_blocks, proc_blocks, view_blocks=None, schema=None, fk_result=None, fk_property_name=None, skipped=None, type_blocks=None, logical_result=None):
    """
    카탈로그(dbcat)별로 묶어서 USE [카탈로그]; 헤더와 함께 SQL 텍스트 조립.
    반환: {catalog_name: sql_text}
    schema는 지정하지 않으면 config.ini [spec_export] mssql_schema(기본 dbo)를 쓴다.
    fk_result가 있으면 오류 없이 읽힌 테이블의 FK 칸을 컬럼의 Extended Property(fk_property_name, 기본 config의 FK 속성 이름)로 저장한다
    (설명과 별개의 속성이라 MS_Description에는 영향이 없다). fk_result가 None이면 FK는 저장하지 않는다.
    """
    schema = schema or RUNTIME["mssql_schema"]
    fk_property_name = fk_property_name or RUNTIME["fk"]["property_name"]
    view_blocks = view_blocks or []
    by_catalog = {}

    def get_bucket(catalog):
        key = catalog or "(알수없음)"
        if key not in by_catalog:
            by_catalog[key] = []
        return by_catalog[key]

    for blk in table_blocks:
        bucket = get_bucket(blk["dbcat"])
        table_name = blk["table_name"]

        if has_value(blk["table_desc"]):
            bucket.append(f"-- TABLE: {sql_comment(table_name)}")
            bucket.append(gen_ext_prop_sql(
                schema, "TABLE", table_name, blk["table_desc"]
            ))

        for field_id, field_desc in blk["fields"]:
            if not has_value(field_desc):
                continue
            minor_expr = (
                f"COLUMNPROPERTY(OBJECT_ID(N'{schema}.{sql_escape(table_name)}'), "
                f"N'{sql_escape(field_id)}', 'ColumnId')"
            )
            bucket.append(f"-- COLUMN: {sql_comment(table_name)}.{sql_comment(field_id)}")
            bucket.append(gen_ext_prop_sql(
                schema, "TABLE", table_name, field_desc,
                level2type="COLUMN", level2name=field_id,
                minor_id_expr=minor_expr,
            ))

    for blk in view_blocks:
        bucket = get_bucket(blk["dbcat"])
        view_name = blk["view_name"]

        if has_value(blk["view_desc"]):
            bucket.append(f"-- VIEW: {sql_comment(view_name)}")
            bucket.append(gen_ext_prop_sql(
                schema, "VIEW", view_name, blk["view_desc"]
            ))

        for field_id, field_desc in blk["fields"]:
            if not has_value(field_desc):
                continue
            minor_expr = (
                f"COLUMNPROPERTY(OBJECT_ID(N'{schema}.{sql_escape(view_name)}'), "
                f"N'{sql_escape(field_id)}', 'ColumnId')"
            )
            bucket.append(f"-- VIEW COLUMN: {sql_comment(view_name)}.{sql_comment(field_id)}")
            bucket.append(gen_ext_prop_sql(
                schema, "VIEW", view_name, field_desc,
                level2type="COLUMN", level2name=field_id,
                minor_id_expr=minor_expr,
            ))

    for blk in proc_blocks:
        bucket = get_bucket(blk["dbcat"])
        proc_name = blk["proc_name"]

        if has_value(blk["proc_desc"]):
            bucket.append(f"-- PROCEDURE: {sql_comment(proc_name)}")
            bucket.append(gen_ext_prop_sql(
                schema, "PROCEDURE", proc_name, blk["proc_desc"]
            ))

        for param_id, param_desc in blk["params"]:
            if not has_value(param_desc):
                continue
            minor_expr = (
                f"(SELECT parameter_id FROM sys.parameters "
                f"WHERE object_id = OBJECT_ID(N'{schema}.{sql_escape(proc_name)}') "
                f"AND name = N'{sql_escape(param_id)}')"
            )
            bucket.append(f"-- PARAMETER: {sql_comment(proc_name)}.{sql_comment(param_id)}")
            bucket.append(gen_ext_prop_sql(
                schema, "PROCEDURE", proc_name, param_desc,
                level2type="PARAMETER", level2name=param_id,
                minor_id_expr=minor_expr,
            ))

    # 논리 FK 메타데이터: FK 열 머리글이 'FK'인 문서에서 오류 없이 읽힌 테이블만 저장한다.
    # 컬럼마다 Extended Property(FK 속성 이름) 하나에 "관계명:부모테이블.부모컬럼" 문자열을 넣을 뿐, 물리 FK는 만들지 않는다.
    # 사용자 지정 테이블 형식의 설명 (MS SQL 전용, 형식 자체와 컬럼의 MS_Description만)
    for catalog_tt, tt_statements in build_table_type_sql(type_blocks or [], schema).items():
        get_bucket(catalog_tt).extend(tt_statements)

    catalogs_with_fk = set()
    if fk_result:
        for (cat, table), info in sorted(fk_result["tables"].items()):
            if info["excluded"]:
                continue
            for col, snap_value in info.get("deletions", {}).items():   # 칸을 비운 FK 삭제(조건부): 현재 값이 스냅샷과 같을 때만
                bucket = get_bucket(cat)
                catalogs_with_fk.add(cat or "(알수없음)")
                minor_expr = (
                    f"COLUMNPROPERTY(OBJECT_ID(N'{schema}.{sql_escape(table)}'), "
                    f"N'{sql_escape(col)}', 'ColumnId')"
                )
                bucket.append(f"-- FK 삭제: {sql_comment(table)}.{sql_comment(col)} (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)")
                bucket.append(gen_ext_prop_drop_sql(schema, info.get("kind", "TABLE"), table, "COLUMN", col, minor_expr, fk_property_name, snap_value))
            if not info["relationships"]:
                continue
            for col, fk_value in info["cells"].items():
                bucket = get_bucket(cat)
                catalogs_with_fk.add(cat or "(알수없음)")
                minor_expr = (
                    f"COLUMNPROPERTY(OBJECT_ID(N'{schema}.{sql_escape(table)}'), "
                    f"N'{sql_escape(col)}', 'ColumnId')"
                )
                bucket.append(f"-- FK: {sql_comment(table)}.{sql_comment(col)} (논리 FK 정보 저장, 물리 FK 아님)")
                bucket.append(gen_ext_prop_sql(
                    schema, info.get("kind", "TABLE"), table, fk_value,
                    level2type="COLUMN", level2name=col,
                    minor_id_expr=minor_expr, prop_name=fk_property_name,
                ))

    # 논리명(Logical_Name 속성): 바뀐 칸만 저장하고, 칸을 비운 것은 '현재 값이 스냅샷과 같을 때만' 삭제한다. 설명(MS_Description)과는 별개의 속성이다.
    catalogs_with_logical = set()
    if logical_result:
        for (cat, table), info in sorted(logical_result["tables"].items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
            bucket = get_bucket(cat)
            catalogs_with_logical.add(cat or "(알수없음)")
            if info["table_save"] is not None:
                bucket.append(f"-- 논리명(테이블): {sql_comment(table)}")
                bucket.append(gen_ext_prop_sql(schema, "TABLE", table, info["table_save"], prop_name=LOGICAL_PROPERTY_NAME))
            if info["table_delete"] is not None:
                bucket.append(f"-- 논리명 삭제(테이블): {sql_comment(table)} (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)")
                bucket.append(gen_ext_prop_drop_sql(schema, "TABLE", table, None, None, "0", LOGICAL_PROPERTY_NAME, info["table_delete"]))
            for col, value in info["col_saves"].items():
                minor_expr = f"COLUMNPROPERTY(OBJECT_ID(N'{schema}.{sql_escape(table)}'), N'{sql_escape(col)}', 'ColumnId')"
                bucket.append(f"-- 논리명(컬럼): {sql_comment(table)}.{sql_comment(col)}")
                bucket.append(gen_ext_prop_sql(schema, "TABLE", table, value, level2type="COLUMN", level2name=col, minor_id_expr=minor_expr, prop_name=LOGICAL_PROPERTY_NAME))
            for col, snap_value in info["col_deletes"].items():
                minor_expr = f"COLUMNPROPERTY(OBJECT_ID(N'{schema}.{sql_escape(table)}'), N'{sql_escape(col)}', 'ColumnId')"
                bucket.append(f"-- 논리명 삭제(컬럼): {sql_comment(table)}.{sql_comment(col)} (칸을 비움; 현재 값이 문서를 뽑은 시점의 값과 같을 때만 삭제)")
                bucket.append(gen_ext_prop_drop_sql(schema, "TABLE", table, "COLUMN", col, minor_expr, LOGICAL_PROPERTY_NAME, snap_value))

    output = {}
    for catalog, statements in by_catalog.items():
        if not statements:
            continue
        try:
            use_name = mssql_bracket_ident(catalog)
        except UnsafeIdentifier as e:
            if skipped is not None:
                skipped.append((catalog, str(e)))
            continue
        extra_props = ([f"{sql_comment(fk_property_name)}(논리 FK)"] if catalog in catalogs_with_fk else []) + ([f"{LOGICAL_PROPERTY_NAME}(논리명)"] if catalog in catalogs_with_logical else [])
        header = [
            f"-- {sql_comment(catalog)} 설명(Description) 반영 SQL - 자동 생성",
            ("-- 물리적 구조는 변경하지 않으며, MS_Description Extended Property만 추가/갱신합니다." if not extra_props else
             f"-- 물리적 구조는 변경하지 않으며, MS_Description / {' / '.join(extra_props)} Extended Property만 추가/갱신합니다."),
            f"-- 주의: 스키마는 config.ini [spec_export] mssql_schema('{schema}')로 가정합니다. 실제 스키마와 다르면 설정을 바꿔서 다시 생성하세요.",
            "-- 실행 전 반드시 대상 DB에서 백업하거나 테스트 환경에서 먼저 검증하세요.",
            "",
            f"USE [{use_name}];",
            "GO",
            "",
        ]
        output[catalog] = "\n".join(header + statements)

    return output


def catalog_from_sheet_name(sheet_name, base_prefix):
    """
    시트명이 'Table Schema_GOLFZON_DB' 형식(생성 시 sanitize_sheet_name으로 만든 이름)이면
    접두사 뒤의 카탈로그명을 추출. 접두사만 있고 뒤에 카탈로그명이 없으면 None 반환
    (그 경우 셀에 적힌 DB Category 값으로 폴백).
    """
    prefix_with_sep = base_prefix + "_"
    if sheet_name.startswith(prefix_with_sep):
        remainder = sheet_name[len(prefix_with_sep):]
        return remainder if remainder else None
    return None


def resolve_catalog(sheet_name, base_prefix, cell_dbcat):
    """
    탭 이름에서 뽑은 카탈로그와 셀에 적힌 DB Category 값 중 더 신뢰할 수 있는 쪽을 고른다.

    Excel 시트명은 31자 제한이 있어서, 카탈로그명이 길면(특히 'Procedure Schema_'처럼
    접두사가 긴 경우) 탭 이름 쪽만 잘릴 수 있다 (예: 'Emergency_Server' -> 'Emergency_Serv').
    셀 값은 이 제한과 무관하게 항상 원본 그대로 저장돼 있으므로, 셀 값을 시트명 생성
    규칙(sanitize_sheet_name)에 그대로 통과시켰을 때 실제 탭 이름과 동일한 결과가
    나오면 - 그 셀 값이 바로 이 탭 이름의 원본(잘렸을 수도, 안 잘렸을 수도 있는 진짜
    소스)이라는 뜻이므로 셀 값을 그대로 신뢰한다. 일치하지 않으면(예: 사용자가 탭
    이름만 따로 바꿨거나 셀 값을 지운 경우) 기존처럼 탭 이름 쪽을 우선한다.
    """
    cat_from_name = catalog_from_sheet_name(sheet_name, base_prefix)
    if cell_dbcat and sanitize_sheet_name(f"{base_prefix}_{cell_dbcat}") == sheet_name:
        return cell_dbcat
    return cat_from_name or cell_dbcat


def run_generate_description_sql():
    set_menu("3번 메뉴(설명 반영 SQL)")
    set_stage("입력")
    print("=== 설명 반영 SQL 생성 (명세서 Excel -> SQL) ===")

    print("--- DB 종류 선택 ---")
    print("  1: MS SQL Server")
    print("  2: MySQL")
    default_engine_choice = "2" if load_config()["dbms"] == "mysql" else "1"
    engine_choice = ask("선택", default_engine_choice)
    engine = "mysql" if engine_choice.strip() == "2" else "mssql"

    config = load_config(engine=engine)
    apply_config(config)  # 경고(잘못된 설정값)는 여기서 한 번만 출력

    input_file = ask("분석할 엑셀 파일명", RUNTIME["reflect_input_file"])

    input_path = resolve_path(input_file)
    set_stage("엑셀 읽기", file=input_path)
    try:
        wb = openpyxl.load_workbook(input_path, data_only=True)
    except FileNotFoundError:
        report_error(f"파일을 찾을 수 없습니다: {input_path}", extra_lines=["입력 파일 상태: " + describe_file_facts(input_path)], file=input_path)
        return
    except Exception as e:
        report_error("엑셀 파일을 여는 중 문제가 발생했습니다", exc=e, extra_lines=["입력 파일 상태: " + describe_file_facts(input_path)], hints=xlsx_open_hints(input_path, e), file=input_path)
        return

    table_blocks = []
    proc_blocks = []
    view_blocks = []
    type_blocks = []   # 사용자 지정 테이블 형식(MS SQL 전용)
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        if sheet_name.startswith("Table Type Schema"):
            blocks = read_table_schema_blocks(ws)   # 테이블 블록과 같은 레이아웃. FK는 쓰지 않으므로 아래에서 FK 처리 대상에서 뺀다
            for b in blocks:
                b["dbcat"] = resolve_catalog(sheet_name, "Table Type Schema", b["dbcat"])
            type_blocks.extend(blocks)
        elif sheet_name.startswith("Table Schema"):
            blocks = read_table_schema_blocks(ws)
            for b in blocks:
                b["dbcat"] = resolve_catalog(sheet_name, "Table Schema", b["dbcat"])
            table_blocks.extend(blocks)
        elif sheet_name.startswith("Procedure Schema"):
            blocks = read_procedure_schema_blocks(ws)
            for b in blocks:
                b["dbcat"] = resolve_catalog(sheet_name, "Procedure Schema", b["dbcat"])
            proc_blocks.extend(blocks)
        elif sheet_name.startswith("View Schema"):
            blocks = read_view_schema_blocks(ws)
            for b in blocks:
                b["dbcat"] = resolve_catalog(sheet_name, "View Schema", b["dbcat"])
            view_blocks.extend(blocks)

    if not table_blocks and not proc_blocks and not view_blocks and not type_blocks:
        report_error("'Table Schema', 'Procedure Schema', 'View Schema', 'Table Type Schema' 로 시작하는 시트를 찾지 못했습니다.", extra_lines=[f"파일의 시트 목록: {wb.sheetnames}"], file=input_path)
        return
    if type_blocks and engine == "mysql":
        print("[참고] 'Table Type Schema' 시트는 MS SQL 전용(사용자 지정 테이블 형식)이라 MySQL 반영 SQL에는 포함하지 않습니다.")

    # FK 칸 검사. 이 검사가 예기치 않게 실패하더라도 설명 반영 SQL 생성은 막지 않는다 (FK만 건너뜀).
    set_stage("FK 칸 검사", file=input_path)
    try:
        fk_result = collect_fk_from_blocks(table_blocks, view_blocks, RUNTIME["fk"])
        report_fk_check(fk_result, input_file)
    except Exception as e:
        fk_result = None
        log_error("FK 칸 검사 중 예기치 않은 오류 - FK는 저장하지 않고 설명 반영 SQL만 생성함", exc=e, file=input_file)
        print(f"[FK 칸 검사] 예기치 않은 오류로 건너뜀 ({type(e).__name__}: {e}). 설명 반영 SQL 생성은 계속합니다.")

    # 논리명 칸 검사. 예기치 않게 실패하면 논리명만 건너뛰고(저장도 삭제도 하지 않음) 설명 반영 SQL 생성은 계속한다.
    set_stage("논리명 검사", file=input_path)
    try:
        logical_result = collect_logical_from_blocks(table_blocks)
        report_logical_check(logical_result, input_file)
    except Exception as e:
        logical_result = None
        log_error("논리명 칸 검사 중 예기치 않은 오류 - 논리명은 저장하지 않고 설명 반영 SQL만 생성함", exc=e, file=input_file)
        print(f"[논리명 검사] 예기치 않은 오류로 건너뜀 ({type(e).__name__}: {e}). 설명 반영 SQL 생성은 계속합니다.")

    skipped_catalogs = []
    set_stage("SQL 생성", file=input_path)
    sql_by_catalog = (
        build_description_sql_mysql(table_blocks, proc_blocks, view_blocks, fk_result, skipped_catalogs, logical_result)
        if engine == "mysql"
        else build_description_sql(table_blocks, proc_blocks, view_blocks, None, fk_result, RUNTIME["fk"]["property_name"], skipped_catalogs, type_blocks, logical_result)
    )
    for catalog, reason in skipped_catalogs:
        print(f"  [차단] {catalog}: {reason}")

    if not sql_by_catalog:
        if skipped_catalogs:
            print(f"\n[주의] {len(skipped_catalogs)}개 카탈로그는 DB 이름이 안전하지 않아 SQL을 만들지 않았습니다. 위 사유를 확인하세요.")
        else:
            print("입력된 Description/Field Description/Param Description 값이 하나도 없어 생성할 SQL이 없습니다.")
        return

    from pathlib import Path
    stem = Path(input_file).stem
    fk_settings = RUNTIME["fk"]

    total_files, blocked = [], []
    for catalog, sql_text in sql_by_catalog.items():
        safe_catalog = sanitize_filename(catalog)
        out_name = f"{stem}_{safe_catalog}_update.sql"
        out_path = resolve_path(out_name)
        set_stage("SQL 파일 쓰기", catalog=catalog, file=out_path)
        ok, violations = write_sql_file_checked(out_path, sql_text, engine, fk_settings["property_name"])
        if not ok:
            blocked.append(out_name)
            report_blocked_sql(out_name, out_path, violations)
            continue
        total_files.append(out_name)
        print(f"  생성됨: {out_name}")

    if total_files:
        print(f"\n완료: 총 {len(total_files)}개 SQL 파일 생성됨.")
    else:
        print("\n생성된 SQL 파일이 없습니다.")
    if blocked:
        print(f"[주의] {len(blocked)}개 파일은 안전장치(메타데이터 전용 검사)에 의해 생성되지 않았습니다. 위 사유를 확인하세요.")
    if skipped_catalogs:
        print(f"[주의] {len(skipped_catalogs)}개 카탈로그는 DB 이름이 안전하지 않아 SQL을 만들지 않았습니다. 위 사유를 확인하세요.")
    print("생성된 SQL은 실행 전 반드시 직접 검토하세요 (이 도구는 SQL을 생성만 하며, DB에 직접 실행하지 않습니다).")


# =========================================================
# 메뉴 4: 테이블/뷰 FK 초기화 SQL 생성 (순수 삭제. 이후 문서와 맞추는 일은 3번 메뉴가 맡는다)
#   - DB에는 읽기 쿼리만 보내고, 삭제는 SQL 파일로만 만든다(직접 실행하지 않는다).
#   - 패턴(%, *, ?)은 '조회된 FK 보유 테이블 이름'을 고르는 데만 쓰고, 삭제 SQL에는 조회된 정확한 이름만 들어간다.
#   - 업무 테이블/설명/구조는 건드리지 않는다. 지우는 것은 FK 정보(MS SQL: FK 확장 속성, MySQL: 관리 테이블의 FK 행)뿐이다.
# =========================================================

MSSQL_FK_RESET_TABLES_SQL = """
    SELECT o.object_id, s.name AS schema_name, o.name AS table_name
    FROM sys.objects o
    JOIN sys.schemas s ON s.schema_id = o.schema_id
    WHERE o.type IN ('U', 'V')
"""


def ask_yes_no(prompt):
    """[y/N] 확인. y, yes, 예, 네만 승인하고 나머지(빈 입력 포함)는 거부한다. 입력이 끊기면(EOF) 거부."""
    try:
        answer = input(f"{prompt} [y/N]: ").strip().lower()
    except EOFError:
        log_warning("입력이 끊겨(EOF) 확인 질문을 '아니오'로 처리함", prompt=prompt)
        return False
    return answer in ("y", "yes", "예", "네")


def is_all_tables_pattern(patterns):
    """패턴 목록이 사실상 '전체'인가: 비어 있거나, 모든 패턴이 와일드카드(%, *)만으로 되어 있음."""
    cleaned = [p for p in patterns if p.strip()]
    return not cleaned or all(set(p.strip()) <= {"%", "*"} for p in cleaned)


def name_matches_patterns(name, patterns):
    """
    FK 초기화용 이름 일치: %, *는 여러 글자, ?는 한 글자, _는 글자 그대로(다른 패턴 입력과 같은 규칙). 대소문자는 구분하지 않는다.
    patterns가 비어 있으면(전체) 모두 일치.
    """
    cleaned = [p.strip() for p in patterns if p.strip()]
    if not cleaned:
        return True
    for pat in cleaned:
        regex = "".join(".*" if ch in "%*" else "." if ch == "?" else re.escape(ch) for ch in pat)
        if re.fullmatch(regex, str(name), re.IGNORECASE | re.DOTALL):
            return True
    return False


def plan_fk_reset_mysql(cursor, database, patterns):
    """MySQL: 관리 테이블의 FK 행에서 패턴에 맞는 테이블과 그 FK를 읽는다(읽기 전용). 반환: {테이블: {컬럼: 값}}"""
    desc_map = load_schema_descriptions_mysql(cursor, database)
    plan = {}
    for (object_type, object_name), entry in desc_map.items():
        if object_type != META_TYPE_FK or not name_matches_patterns(object_name, patterns):
            continue
        stored = entry.get(META_KEY_FKS, {}) if isinstance(entry, dict) else {}
        if isinstance(stored, dict) and stored:
            plan[object_name] = {str(c): ("" if v is None else str(v)) for c, v in stored.items()}
    return plan


def plan_fk_reset_mssql(cursor, patterns, prop_name):
    """MS SQL: FK 확장 속성이 있는 컬럼을 읽고, 패턴에 맞는 테이블만 고른다(읽기 전용). 반환: {(스키마, 테이블): {컬럼: 값}}"""
    fks = get_catalog_fks(cursor, prop_name)
    cursor.execute(MSSQL_FK_RESET_TABLES_SQL)
    names = {row.object_id: (row.schema_name, row.table_name) for row in cursor.fetchall()}
    plan = {}
    for oid, cols in fks.items():
        if oid in names and name_matches_patterns(names[oid][1], patterns):
            plan[names[oid]] = {str(c): ("" if v is None else str(v)) for c, v in cols.items()}
    return plan


def build_mssql_fk_reset_sql(catalog, plan, prop_name):
    """
    MS SQL FK 초기화 SQL: 조회된 (스키마, 테이블, 컬럼)의 FK 속성만 지운다. 지우기 전 값은 주석으로 남긴다.
    IF EXISTS로 감싸 반복 실행해도 안전하다(이미 없으면 아무 일도 하지 않는다). 대상 이름에 ' 가 있어도 이스케이프한다.
    스키마/카탈로그 이름에 안전하지 않은 글자가 있으면 UnsafeIdentifier. 반환: SQL 텍스트 (대상이 없으면 None)
    """
    use_name = mssql_bracket_ident(catalog)
    prop_escaped = sql_escape(prop_name)
    parts = []
    for (schema, table), cols in sorted(plan.items()):
        mssql_bracket_ident(schema)   # 안전하지 않은 스키마 이름이면 예외 -> 호출한 쪽에서 그 테이블을 제외한다
        for col, value in sorted(cols.items()):
            oid = f"OBJECT_ID(N'{sql_escape(schema)}.{sql_escape(table)}')"
            parts.append(f"-- FK 초기화: {sql_comment(schema)}.{sql_comment(table)}.{sql_comment(col)} (삭제 전 값: {sql_comment(value)})")
            parts.append("\n".join([
                "IF EXISTS (",
                "    SELECT 1 FROM sys.extended_properties ep",
                f"    WHERE ep.major_id = {oid}",
                f"      AND ep.minor_id = COLUMNPROPERTY({oid}, N'{sql_escape(col)}', 'ColumnId')",
                f"      AND ep.name = N'{prop_escaped}'",
                ")",
                "BEGIN",
                "    EXEC sp_dropextendedproperty",
                f"        @name = N'{prop_escaped}',",
                f"        @level0type = N'SCHEMA', @level0name = N'{sql_escape(schema)}',",
                f"        @level1type = N'TABLE', @level1name = N'{sql_escape(table)}',",
                f"        @level2type = N'COLUMN', @level2name = N'{sql_escape(col)}';",
                "END",
                "GO",
                "",
            ]))
    if not parts:
        return None
    header = [
        f"-- {sql_comment(catalog)} 테이블/뷰 FK 초기화 SQL (자동 생성)",
        f"-- 조회된 테이블의 컬럼에서 FK 확장 속성({sql_comment(prop_name)})만 지웁니다. 테이블/컬럼 정의, 설명(MS_Description), 다른 속성은 건드리지 않습니다.",
        "-- 이 파일을 만든 뒤 FK가 바뀌었더라도 그 시점의 값과 상관없이 지웁니다. 지우기 전 값은 아래 주석에 남겨 두었습니다.",
        "-- 주의: 삭제는 되돌릴 수 없습니다. 실행 전 반드시 직접 검토하세요.",
        "",
        f"USE [{use_name}];",
        "GO",
        "",
    ]
    return "\n".join(header + parts)


def build_mysql_fk_reset_sql(database, plan):
    """
    MySQL FK 초기화 SQL: 조회된 테이블의 FK 행만 관리 테이블에서 지운다(정확한 이름, WHERE 필수). 지우기 전 값은 주석으로 남긴다.
    설명 행(TABLE 등)과 업무 테이블은 건드리지 않는다. 반환: SQL 텍스트 (대상이 없으면 None)
    """
    meta = RUNTIME["mysql_meta_table"]
    parts = []
    for table, cols in sorted(plan.items()):
        for col, value in sorted(cols.items()):
            parts.append(f"-- FK 초기화: {sql_comment(table)}.{sql_comment(col)} (삭제 전 값: {sql_comment(value)})")
        parts.append(f"DELETE FROM {meta} WHERE db_name = {mysql_str(database)} AND object_type = '{META_TYPE_FK}' AND object_name = {mysql_str(table)};")
    if not parts:
        return None
    header = [
        f"-- {sql_comment(database)} 테이블/뷰 FK 초기화 SQL (자동 생성)",
        f"-- 조회된 테이블의 FK 정보({meta}의 object_type='{META_TYPE_FK}' 행)만 지웁니다. 업무 테이블, 설명 행은 건드리지 않습니다.",
        "-- 이 파일을 만든 뒤 FK가 바뀌었더라도 그 시점의 값과 상관없이 지웁니다. 지우기 전 값은 아래 주석에 남겨 두었습니다.",
        "-- 주의: 삭제는 되돌릴 수 없습니다. 실행 전 반드시 직접 검토하세요.",
        "",
        *MYSQL_SESSION_PREAMBLE,
        "",
        f"USE `{mysql_ident(database)}`;",
        "",
    ]
    return "\n".join(header + parts) + "\n"


def append_fk_reset_log(system_name, plans, files):
    """FK 초기화 SQL을 만들 때마다 대상/삭제 전 값/생성한 파일을 시각과 함께 fk_log_file에 누적 기록한다(BOM 없는 UTF-8)."""
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out = [f"===== {timestamp} - FK 초기화 SQL 생성 ({sql_comment(system_name)}) ====="]
    for catalog, plan in plans.items():
        n_cols = sum(len(c) for c in plan.values())
        out.append(f"[카탈로그] {sql_comment(catalog)}: 테이블 {len(plan)}개, FK {n_cols}건")
        for key, cols in sorted(plan.items()):
            tname = ".".join(key) if isinstance(key, tuple) else key
            for col, value in sorted(cols.items()):
                out.append(f"[삭제 전 값] {sql_comment(tname)}.{sql_comment(col)} = {sql_comment(value)}")
    for f in files:
        out.append(f"[생성한 파일] {sql_comment(f)}")
    out.append("")
    with open(resolve_path(RUNTIME["fk_log_file"]), "a", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")


def collect_inputs_fk_reset(config, engine):
    """FK 초기화에 필요한 입력만 받는다(접속 정보 + 카탈로그 + 테이블 패턴). 프로시저/뷰 패턴은 묻지 않는다."""
    system_name = ask("System 이름 (파일 이름에 쓰임)", config["system_name"])
    if engine == "mysql":
        host = ask("MySQL 서버 주소 (예: 127.0.0.1 또는 mysql.internal)")
        port_raw = ask("포트", "3306")
        try:
            port = int(port_raw)
        except ValueError:
            port = 3306
        catalogs = parse_patterns(ask("데이터베이스 이름 (콤마로 여러 개 가능)", format_pattern_list(config["catalog"])))
        conn_info = {"host": host, "port": port, "mysql_user": ask("MySQL 로그인 ID"),
                     "mysql_password": ask_password("MySQL 로그인 비밀번호 (입력한 글자 수만큼 * 표시됨): ")}
    else:
        server = ask("SQL Server 주소 (예: MYSERVER\\INSTANCE 또는 IP,PORT)")
        catalogs = parse_patterns(ask("DB Catalog 이름 (콤마로 여러 개 가능)", format_pattern_list(config["catalog"])))
        print("\n--- 접속 방식 선택 ---")
        print("  1: AD 계정(Windows 통합인증)")
        print("  2: SQL Server 로그인 (ID/PW)")
        auth_choice = ask("선택", "1")
        sql_login = sql_password = None
        if auth_choice.strip() == "2":
            sql_login = ask("SQL Server 로그인 ID")
            sql_password = ask_password("SQL Server 로그인 비밀번호 (입력한 글자 수만큼 * 표시됨): ")
        conn_info = {"server": server, "auth_type": "sql" if auth_choice.strip() == "2" else "ad", "sql_login": sql_login, "sql_password": sql_password}
    if not catalogs:
        report_error("데이터베이스(카탈로그)는 최소 1개 이상 입력해야 합니다.", level="WARN")
        sys.exit(1)
    print("\n--- 초기화할 테이블/뷰 ---")
    print("  테이블 이름을 콤마로 구분해 입력합니다. % 또는 * = 여러 글자, ? = 한 글자 (예: order%,emp)")
    print("  아무것도 입력하지 않으면 FK가 저장된 '전체 테이블'이 대상이 됩니다 (확인을 두 번 받습니다).")
    patterns = parse_patterns(ask("테이블/뷰 이름 패턴 (빈 입력 = 전체)", ""))
    return {"system_name": system_name, "engine": engine, "catalogs": catalogs, "patterns": patterns, "conn": conn_info}


def run_fk_reset():
    set_menu("4번 메뉴(FK 초기화)")
    set_stage("입력")
    print("=== 테이블/뷰 FK 초기화 SQL 생성 (FK 정보만 지우는 SQL을 만들어 줍니다. 직접 실행하지 않습니다) ===")
    print("--- DB 종류 선택 ---")
    print("  1: MS SQL Server")
    print("  2: MySQL")
    engine = "mysql" if ask("선택", "2" if load_config()["dbms"] == "mysql" else "1").strip() == "2" else "mssql"
    config = load_config(engine=engine)
    apply_config(config)
    inputs = collect_inputs_fk_reset(config, engine)
    patterns, catalogs, conn_info = inputs["patterns"], inputs["catalogs"], inputs["conn"]
    fk_prop = RUNTIME["fk"]["property_name"]
    all_tables = is_all_tables_pattern(patterns)

    # 전체(빈 입력 또는 와일드카드만)는 조회하기 전에 먼저 한 번 묻는다
    if all_tables:
        print()
        if not ask_yes_no("전체 FK가 지워집니다. 삭제하시겠습니까?"):
            print("취소했습니다. 아무것도 만들지 않았습니다.")
            return

    # 1단계: 읽기 전용 조회로 실제 저장된 FK를 모은다
    plans, skipped, failed_catalogs = {}, [], []
    for catalog in catalogs:
        print(f"\n=== [{catalog}] 저장된 FK 조회 중 ({'MySQL' if engine == 'mysql' else 'MS SQL'}) ===")
        try:
            if engine == "mysql":
                conn = connect_mysql(conn_info["host"], conn_info["port"], conn_info["mysql_user"], conn_info["mysql_password"], catalog)
            else:
                conn = connect(conn_info["server"], catalog, auth_type=conn_info["auth_type"], sql_login=conn_info["sql_login"], sql_password=conn_info["sql_password"])
        except Exception as e:
            report_error(f"'{catalog}' 연결 실패", exc=e, catalog=catalog)
            failed_catalogs.append(catalog)
            continue
        try:
            cursor = conn.cursor()
            plan = plan_fk_reset_mysql(cursor, catalog, patterns) if engine == "mysql" else plan_fk_reset_mssql(cursor, patterns, fk_prop)
        finally:
            conn.close()
        if plan:
            plans[catalog] = plan

    total_tables = sum(len(p) for p in plans.values())
    total_fks = sum(len(c) for p in plans.values() for c in p.values())
    if not plans:
        if failed_catalogs and len(failed_catalogs) == len(catalogs):
            # 조회 자체를 못 한 것이므로 'FK가 없다'로 오해하지 않게 구분해서 알린다
            print(f"\n모든 카탈로그({', '.join(failed_catalogs)})에 접속에 실패해서 저장된 FK를 조회하지 못했습니다. 접속 정보를 확인하세요. 아무것도 만들지 않았습니다.")
        else:
            print("\n삭제할 FK가 없습니다 (패턴에 맞는 테이블에 저장된 FK가 없음). 아무것도 만들지 않았습니다.")
            if failed_catalogs:
                print(f"  ※ 접속에 실패한 카탈로그({', '.join(failed_catalogs)})는 조회하지 못했습니다.")
        return
    if failed_catalogs:
        print(f"\n[주의] 접속에 실패한 카탈로그({', '.join(failed_catalogs)})는 조회하지 못해서 아래 대상에 포함되지 않습니다.")

    # 2단계: 무엇이 지워지는지 보여준다
    print(f"\n[삭제 대상] 테이블 {total_tables}개, FK {total_fks}건")
    shown = 0
    for catalog, plan in plans.items():
        print(f"  - {catalog}: 테이블 {len(plan)}개, FK {sum(len(c) for c in plan.values())}건")
        for key, cols in sorted(plan.items()):
            tname = ".".join(key) if isinstance(key, tuple) else key
            for col, value in sorted(cols.items()):
                if shown < 30:
                    print(f"      {tname}.{col} = {value}")
                shown += 1
    if shown > 30:
        print(f"      ... 외 {shown - 30}건 (전체는 생성되는 SQL 파일의 주석과 {RUNTIME['fk_log_file']}에 남깁니다)")

    # 3단계: 확인. 전체는 대상 테이블 수를 보여주며 한 번 더 묻는다
    if all_tables:
        if not ask_yes_no(f"{total_tables}개 테이블의 FK가 삭제되는데 정말 삭제하시겠습니까?"):
            print("취소했습니다. 아무것도 만들지 않았습니다.")
            return
    else:
        if not ask_yes_no(f"위 {total_tables}개 테이블의 FK {total_fks}건을 지우는 SQL을 만들까요?"):
            print("취소했습니다. 아무것도 만들지 않았습니다.")
            return

    # 4단계: SQL 파일 생성 (안전장치를 통과해야 파일이 만들어진다)
    files, blocked = [], []
    for catalog, plan in plans.items():
        file_name = f"{sanitize_filename(inputs['system_name'])}_{sanitize_filename(catalog)}_fk_reset.sql"
        out_path = resolve_path(file_name)
        usable = dict(plan)
        try:
            if engine == "mysql":
                sql_text = build_mysql_fk_reset_sql(catalog, usable)
            else:
                for key in list(usable):                       # 안전하지 않은 스키마 이름의 테이블은 제외하고 알린다
                    try:
                        mssql_bracket_ident(key[0])
                    except UnsafeIdentifier as e:
                        print(f"  [제외] {'.'.join(key)}: {e}")
                        skipped.append(key)
                        del usable[key]
                sql_text = build_mssql_fk_reset_sql(catalog, usable, fk_prop)
        except UnsafeIdentifier as e:
            print(f"  [차단] {catalog}: {e}")
            blocked.append(file_name)
            continue
        if not sql_text:
            continue
        ok, violations = write_sql_file_checked(out_path, sql_text, engine, fk_prop)
        if ok:
            files.append(file_name)
            print(f"  생성됨: {file_name}")
        else:
            blocked.append(file_name)
            report_blocked_sql(file_name, out_path, violations)
    if files:
        append_fk_reset_log(inputs["system_name"], plans, files)
        print(f"\n완료: {len(files)}개 SQL 파일 생성됨. 삭제 대상과 삭제 전 값은 {RUNTIME['fk_log_file']}에도 기록했습니다.")
        print("생성된 SQL은 실행 전 반드시 직접 검토하세요 (이 도구는 SQL을 생성만 하며, DB에 직접 실행하지 않습니다).")
        print("초기화 후 문서와 다시 맞추려면 3번 메뉴(문서 -> SQL)를 사용하세요.")
    if blocked:
        print(f"[주의] {len(blocked)}개 파일은 만들어지지 않았습니다. 위 사유를 확인하세요.")


# =========================================================
# 메뉴 1: 설명 수정 스크립트 생성 (대상 이름만 넣으면, 수정할 설명만 '' 안에 입력하면 되는 SQL을 만들어 준다)
#   - DB에는 접속하지 않고 SQL 파일과 화면 출력만 만든다. 구조는 바꾸지 않고 설명만 추가/수정한다.
#   - MS SQL: 맨 위에 변수(@DescriptionValue, @TableName ...)를 선언하고, 있으면 sys.sp_updateextendedproperty, 없으면 sys.sp_addextendedproperty
#   - MySQL: 관리 테이블(Schema_Description)에 JSON 설명을 부분 갱신(경로 없는 JSON_MERGE_PATCH)
# =========================================================

# (번호, 표시 이름, MS SQL level1type, MySQL object_type, 하위 항목 이름, 하위 level2type, MS SQL 전용 여부)
EDIT_OBJECT_KINDS = [
    ("1", "테이블", "TABLE", META_TYPE_TABLE, None, None, False),
    ("2", "테이블 컬럼", "TABLE", META_TYPE_TABLE, "컬럼", "COLUMN", False),
    ("3", "프로시저", "PROCEDURE", META_TYPE_PROCEDURE, None, None, False),
    ("4", "프로시저 파라미터", "PROCEDURE", META_TYPE_PROCEDURE, "파라미터", "PARAMETER", False),
    ("5", "뷰", "VIEW", META_TYPE_VIEW, None, None, False),
    ("6", "뷰 컬럼", "VIEW", META_TYPE_VIEW, "컬럼", "COLUMN", False),
    ("7", "사용자 지정 테이블 형식", "TYPE", None, None, None, True),
    ("8", "사용자 지정 테이블 형식 컬럼", "TYPE", None, "컬럼", "COLUMN", True),
]
_EDIT_PARENT_VAR = {"TABLE": "TableName", "PROCEDURE": "ProcedureName", "VIEW": "ViewName", "TYPE": "TypeName"}
_EDIT_CHILD_VAR = {"COLUMN": "ColumnName", "PARAMETER": "ParameterName"}
EDIT_MAX_TARGETS = 50
EDIT_DESC_MAX_CHARS = 4000


def split_edit_names(text):
    """콤마로 구분한 이름 목록(앞뒤 공백 제거, 빈 항목/중복 제거, 순서 유지). 이름 안에 콤마는 쓸 수 없다."""
    seen, out = set(), []
    for part in str(text).split(","):
        name = part.strip()
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def check_edit_name(name, what):
    """대상 이름 검사: 비어 있거나 제어 문자(줄바꿈/탭 등)가 있으면 거부한다(줄 단독 GO 등으로 SQL이 잘리는 것을 막기 위함)."""
    text = str(name)
    if not text.strip():
        raise UnsafeIdentifier(f"{what} 이름이 비어 있음")
    bad = sorted({ch for ch in text if ord(ch) < 32 or ch == "\x7f"})
    if bad:
        raise UnsafeIdentifier(f"{what} 이름 {text!r}에 줄바꿈/제어 문자가 있어 스크립트를 만들 수 없음")
    return text


def check_edit_schema(schema):
    """MS SQL 스키마 이름: 영문/숫자/밑줄 128자 이내(설정 mssql_schema와 같은 기준)."""
    if not re.fullmatch(r"[A-Za-z0-9_]{1,128}", str(schema)):
        raise UnsafeIdentifier(f"스키마 이름 {schema!r}은(는) 영문/숫자/밑줄 128자 이내만 쓸 수 있음")
    return str(schema)


def _mssql_edit_condition(kind_level1, level2type, parent_var, child_var, schema):
    """MS SQL 설명 수정 스크립트의 IF EXISTS 조건(있으면 update, 없으면 add). 객체/컬럼은 class = 1, 파라미터는 class = 2,
    사용자 지정 테이블 형식은 class가 달라서 쓰기/읽기에 서버에서 확인된 sys.fn_listextendedproperty로 확인한다."""
    obj = f"OBJECT_ID(N'{schema}.' + @{parent_var})"
    if kind_level1 == "TYPE":
        lvl2 = f", N'COLUMN', @{child_var}" if level2type else ", NULL, NULL"
        return ["    SELECT 1 FROM sys.fn_listextendedproperty(N'MS_Description', N'SCHEMA', N'" + schema + f"', N'TYPE', @{parent_var}{lvl2})"]
    if level2type == "COLUMN":
        return ["    SELECT 1 FROM sys.extended_properties ep", "    WHERE ep.class = 1", f"      AND ep.major_id = {obj}", "      AND ep.minor_id = (",
                "            SELECT c.column_id FROM sys.columns c", f"            WHERE c.object_id = {obj} AND c.name = @{child_var}", "        )", "      AND ep.name = N'MS_Description'"]
    if level2type == "PARAMETER":
        return ["    SELECT 1 FROM sys.extended_properties ep", "    WHERE ep.class = 2", f"      AND ep.major_id = {obj}", "      AND ep.minor_id = (",
                "            SELECT p.parameter_id FROM sys.parameters p", f"            WHERE p.object_id = {obj} AND p.name = @{child_var}", "        )", "      AND ep.name = N'MS_Description'"]
    return ["    SELECT 1 FROM sys.extended_properties ep", "    WHERE ep.class = 1", f"      AND ep.major_id = {obj}", "      AND ep.minor_id = 0", "      AND ep.name = N'MS_Description'"]


def build_edit_description_mssql(catalog, schema, kind, parents, children=None):
    """
    MS SQL 설명 수정 스크립트. 대상마다 한 배치(GO로 끝남): 변수 선언 -> 설명 값(비어 있는 N'') -> IF EXISTS(update) ELSE(add).
    kind: EDIT_OBJECT_KINDS의 한 항목. parents: 테이블/프로시저/뷰/형식 이름 목록(하위 항목 종류이면 이름 하나).
    children: 하위 항목(컬럼/파라미터) 이름 목록(하위 항목 종류가 아니면 None).
    반환: (SQL 텍스트, 대상 개수). 이름이 안전하지 않으면 UnsafeIdentifier.
    """
    _, label, level1, _, _child_label, level2, _ = kind
    schema = check_edit_schema(schema)
    use_name = mssql_bracket_ident(catalog)
    parent_what = label.replace(" 컬럼", "").replace(" 파라미터", "")
    parent_var = _EDIT_PARENT_VAR[level1]
    child_var = _EDIT_CHILD_VAR.get(level2)
    # 대상 목록: (부모 이름, 하위 항목 이름 또는 None)
    if level2:
        pairs = [(check_edit_name(parents if isinstance(parents, str) else parents[0], parent_what), check_edit_name(c, _child_label)) for c in children]
    else:
        pairs = [(check_edit_name(nm, parent_what), None) for nm in parents]
    if len(pairs) > EDIT_MAX_TARGETS:
        raise UnsafeIdentifier(f"한 번에 만들 수 있는 대상은 {EDIT_MAX_TARGETS}개까지")
    blocks = []
    for i, (parent, child) in enumerate(pairs, 1):
        if level2 == "PARAMETER" and not str(child).startswith("@"):
            child = "@" + str(child)   # MS SQL 프로시저 파라미터 이름은 @로 시작
        shown = f"{schema}.{parent}" + (f".{child}" if child else "")
        lvl1 = f"        @level1type = N'{level1}'," + (" " if level1 == "TYPE" else "  ") + f"@level1name = @{parent_var}"
        call_tail = lvl1 + (f",\n        @level2type = N'{level2}', @level2name = @{child_var};" if level2 else ";")
        call = (f"        @name = N'MS_Description', @value = @DescriptionValue,\n"
                f"        @level0type = N'SCHEMA', @level0name = N'{schema}',\n{call_tail}")
        lines = [f"-- [{i}/{len(pairs)}] {label}: {sql_comment(shown)}",
                 "-- ★ 아래 SET 줄의 N'' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개로 입력. 줄바꿈은 N'첫 줄' + NCHAR(13) + NCHAR(10) + N'둘째 줄' 처럼 잇기. 비워 두면 빈 설명이 저장됩니다)",
                 "DECLARE @DescriptionValue NVARCHAR(4000);", "SET @DescriptionValue = N'';", "",
                 f"DECLARE @{parent_var} SYSNAME = N'{sql_escape(parent)}';"]
        if level2:
            lines.append(f"DECLARE @{child_var} SYSNAME = N'{sql_escape(child)}';")
        lines += ["", "IF EXISTS ("] + _mssql_edit_condition(level1, level2, parent_var, child_var, schema) + [")",
                  "BEGIN", "    EXEC sys.sp_updateextendedproperty", call, "END", "ELSE", "BEGIN", "    EXEC sys.sp_addextendedproperty", call, "END", "GO", ""]
        blocks.append("\n".join(lines))
    header = [f"-- {sql_comment(catalog)} 설명 수정 스크립트 (자동 생성)",
              "-- 사용법: 각 블록의 'SET @DescriptionValue = N'';' 에서 N'' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.",
              f"-- 테이블/컬럼/인덱스/뷰 같은 구조는 바꾸지 않고, MS_Description 확장 속성만 추가/수정합니다. (스키마는 '{schema}'로 가정)",
              "-- 이름이 틀리면(없는 객체) 서버가 오류를 내고 아무것도 바뀌지 않습니다. 실행 전 반드시 직접 검토하세요.", "",
              f"USE [{use_name}];", "GO", ""]
    return "\n".join(header + blocks), len(pairs)


def build_edit_description_mysql(database, kind, parents, children=None):
    """
    MySQL 설명 수정 스크립트: 관리 테이블(Schema_Description)에 설명을 부분 갱신한다.
    설명 값만 사용자 변수(@DescriptionValue)에 넣고, 이름은 문자열 리터럴로 쓴다(사용자 변수를 컬럼과 비교하면 서버/연결의 콜레이션이 다를 때 오류가 날 수 있어서).
    경로를 쓰지 않는 JSON_MERGE_PATCH + JSON_OBJECT라서 이름에 '-'나 역슬래시가 있어도 안전하고, 설명의 따옴표/줄바꿈은 JSON_OBJECT가 처리한다.
    반환: (SQL 텍스트, 대상 개수).
    """
    _, label, _level1, obj_type, child_label, level2, mssql_only = kind
    if mssql_only or obj_type is None:
        raise UnsafeIdentifier(f"'{label}'은(는) MS SQL 전용 객체라 MySQL에는 없음")
    use_name = mysql_ident(database)
    parent_what = label.replace(" 컬럼", "").replace(" 파라미터", "")
    desc_key = {META_TYPE_TABLE: META_KEY_TABLE_DESC, META_TYPE_VIEW: META_KEY_VIEW_DESC, META_TYPE_PROCEDURE: META_KEY_PROC_DESC}[obj_type]
    sub_key = META_KEY_PARAMS if obj_type == META_TYPE_PROCEDURE else META_KEY_COLUMNS
    if level2:
        pairs = [(check_edit_name(parents if isinstance(parents, str) else parents[0], parent_what), check_edit_name(c, child_label)) for c in children]
    else:
        pairs = [(check_edit_name(nm, parent_what), None) for nm in parents]
    if len(pairs) > EDIT_MAX_TARGETS:
        raise UnsafeIdentifier(f"한 번에 만들 수 있는 대상은 {EDIT_MAX_TARGETS}개까지")
    meta = RUNTIME["mysql_meta_table"]
    blocks = []
    for i, (parent, child) in enumerate(pairs, 1):
        where = f"WHERE db_name = {mysql_str(database)} AND object_type = '{obj_type}' AND object_name = {mysql_str(parent)}"
        shown = f"{database}.{parent}" + (f".{child}" if child else "")
        value_json = f"JSON_OBJECT({mysql_str(desc_key)}, @DescriptionValue)" if child is None else f"JSON_OBJECT({mysql_str(sub_key)}, JSON_OBJECT({mysql_str(child)}, @DescriptionValue))"
        blocks.append("\n".join([
            f"-- [{i}/{len(pairs)}] {label}: {sql_comment(shown)}",
            "-- ★ 아래 SET 줄의 '' 따옴표 안에 수정할 설명만 입력하세요. (작은따옴표는 '' 두 개, 역슬래시는 \\\\ 두 개, 줄바꿈은 \\n 으로 입력. 비워 두면 빈 설명이 저장됩니다)",
            "-- ※ 설명이 역슬래시(\\)로 끝나면 일부 클라이언트(Azure Data Studio 등)가 문장을 잘못 나눕니다. 그때는 CONCAT('경로', CHAR(92)) 처럼 끝의 역슬래시를 CHAR(92)로 이으세요.",
            "SET @DescriptionValue = '';",
            f"INSERT INTO {meta} (db_name, object_type, object_name, description)",
            f"VALUES ({mysql_str(database)}, '{obj_type}', {mysql_str(parent)}, JSON_OBJECT())",
            "ON DUPLICATE KEY UPDATE object_name = object_name;",
            f"UPDATE {meta}", f"SET description = JSON_MERGE_PATCH(description, {value_json})", f"{where};", ""]))
    header = [f"-- {sql_comment(database)} 설명 수정 스크립트 (자동 생성)",
              "-- 사용법: 각 블록의 \"SET @DescriptionValue = '';\" 에서 '' 의 따옴표 안에만 수정할 설명을 입력한 뒤 실행하세요.",
              f"-- 업무 테이블/뷰/프로시저는 건드리지 않고, 관리 테이블 {meta}의 설명만 추가/수정합니다.",
              "-- 이름이 실제 객체와 다르면 그 이름의 설명 행이 만들어집니다(2번 메뉴 명세서 생성의 고아 감지가 나중에 알려 줍니다). 실행 전 직접 검토하세요.", "",
              *MYSQL_SESSION_PREAMBLE, "", schema_description_ddl(meta) + ";", "", f"USE `{use_name}`;", ""]
    return "\n".join(header + blocks), len(pairs)


def run_edit_description():
    set_menu("1번 메뉴(설명 수정 스크립트)")
    set_stage("입력")
    print("=== 설명 수정 스크립트 생성 (대상 이름만 넣으면, 수정할 설명만 '' 안에 입력하면 되는 SQL을 만들어 줍니다) ===")
    print("--- DB 종류 선택 ---")
    print("  1: MS SQL Server")
    print("  2: MySQL")
    engine = "mysql" if ask("선택", "2" if load_config()["dbms"] == "mysql" else "1").strip() == "2" else "mssql"
    config = load_config(engine=engine)
    apply_config(config)
    first_catalog = config["catalog"][0] if config["catalog"] else ""
    catalog = ask("DB Catalog 이름" if engine == "mssql" else "데이터베이스 이름", first_catalog).strip()
    schema = RUNTIME["mssql_schema"]
    if engine == "mssql":
        schema = ask("스키마 이름", schema).strip()
    print("\n--- 객체 종류 선택 ---")
    kinds = [k for k in EDIT_OBJECT_KINDS if engine == "mssql" or not k[6]]
    for k in kinds:
        print(f"  {k[0]}: {k[1]}")
    kind_choice = ask("선택", "1").strip()   # 입력은 한 번만 받는다(비교 반복문 안에서 묻지 않도록)
    kind = next((k for k in kinds if k[0] == kind_choice), None)
    if kind is None:
        report_error("목록에 없는 객체 종류입니다.", level="WARN")
        return
    label, child_label = kind[1], kind[4]
    parent_what = label.replace(" 컬럼", "").replace(" 파라미터", "")
    if child_label:
        parents = ask(f"{parent_what} 이름").strip()
        children = split_edit_names(ask(f"{child_label} 이름 (콤마로 여러 개 가능)"))
        if not children:
            report_error(f"{child_label} 이름을 입력하세요.", level="WARN")
            return
    else:
        parents = split_edit_names(ask(f"{label} 이름 (콤마로 여러 개 가능)"))
        children = None
        if not parents:
            report_error("대상 이름을 입력하세요.", level="WARN")
            return
    try:
        if not catalog:
            raise UnsafeIdentifier("DB(카탈로그) 이름이 비어 있음")
        sql_text, count = (build_edit_description_mssql(catalog, schema, kind, parents, children) if engine == "mssql"
                           else build_edit_description_mysql(catalog, kind, parents, children))
    except UnsafeIdentifier as e:
        print(f"[차단] {e}")
        return
    file_name = f"{sanitize_filename(config['system_name'])}_{sanitize_filename(catalog)}_desc_edit.sql"
    out_path = resolve_path(file_name)
    ok, violations = write_sql_file_checked(out_path, sql_text, engine, RUNTIME["fk"]["property_name"])
    if not ok:
        report_blocked_sql(file_name, out_path, violations)
        return
    print("\n" + "=" * 70 + f"\n{sql_text}\n" + "=" * 70)
    print(f"\n완료: {file_name} 생성됨 (대상 {count}개). 위 스크립트(또는 파일)에서 설명을 입력하는 줄의 따옴표 안에만 수정할 내용을 넣고 실행하세요.")
    print("생성된 SQL은 실행 전 반드시 직접 검토하세요 (이 도구는 SQL을 생성만 하며, DB에 직접 실행하지 않습니다).")


# 기본 선택(엔터만 쳤을 때): 기존에 1번이던 '명세서 생성'을 그대로 유지한다(메뉴가 한 칸씩 밀려서 2번)
# =========================================================
# 5. ERwin 등록용 엑셀 추출 (명세서 Excel -> ERwin 표준 엑셀)
# =========================================================
# 명세서(2번 메뉴 전체 생성 결과)를 ERwin의 "MicrosoftExcel(Metadata Excel Format)" 브리지가 읽는 표준 엑셀(Models, Packages, Domains,
# Constraints, Relationships 5개 시트)로 바꾼다. ERwin은 입력이 아니다(DB -> 명세서 -> ERwin 한 방향).
#   - 빈 양식(erwin_template.xlsx, 머리글과 메모만 있는 5개 시트)을 열어 Models와 Relationships 시트를 채운다.
#   - 논리 이름(Business Name)은 명세서의 Logical Name 열이다. 비어 있으면 영문 물리 이름을 쓴다(이 변환에서만).
#   - 아래 표들은 ERwin 형식과 변환 규칙이라 config.ini 대상이 아니다(고정값).

ERWIN_FIRST_DATA_ROW = 4
ERWIN_DBMS_TYPE = "MICROSOFT SQL SERVER"
ERWIN_SCHEMA = "_no_name_"                 # 스키마 없음 표기(기존 ERwin 모델 대부분의 값)
ERWIN_SUBJECT_AREA = "<Main Subject Area>"
ERWIN_NULL_YES, ERWIN_NULL_NO = "Yes", "No"
ERWIN_PK_NAME_TEMPLATE = "PK_{table}"
ERWIN_AK_NAME_TEMPLATE = "AK_{table}_{column}"
ERWIN_REL_NAME_TEMPLATE, ERWIN_REL_FK_NAME_TEMPLATE = "R/{n}", "R_{n}"
ERWIN_REL_IDENTIFYING, ERWIN_REL_NON_IDENTIFYING = "Aggregation", "Association"
ERWIN_REL_SOURCE_REQUIRED, ERWIN_REL_SOURCE_OPTIONAL, ERWIN_REL_DEST = "1", "0..1", "0..*"
ERWIN_LENGTH_TYPES = {"char", "varchar", "nchar", "nvarchar", "binary", "varbinary"}
ERWIN_PRECISION_TYPES = {"numeric", "decimal"}
ERWIN_IGNORE_DEFAULTS = {"NULL"}
ERWIN_DEFAULT_FUNCTIONS = {"CURRENT_TIMESTAMP", "GETDATE()"}
ERWIN_CHAR_LIKE = {"char", "varchar", "nchar", "nvarchar", "text", "ntext"}

# MySQL 타입 -> ERwin 모델(SQL Server 어휘) 타입. 값에 (max) 또는 (숫자)가 있으면 명세서의 길이보다 우선한다. 목록에 없는 타입과 MS SQL 명세서는 그대로 쓴다.
ERWIN_TYPE_MAP_MYSQL = {
    "tinyint": "tinyint", "smallint": "smallint", "mediumint": "int", "int": "int", "integer": "int", "bigint": "bigint", "bit": "bit",
    "float": "float", "double": "float", "real": "float", "decimal": "decimal", "numeric": "numeric",
    "char": "char", "varchar": "varchar", "tinytext": "varchar(max)", "text": "varchar(max)", "mediumtext": "varchar(max)", "longtext": "varchar(max)",
    "tinyblob": "varbinary(max)", "blob": "varbinary(max)", "mediumblob": "varbinary(max)", "longblob": "varbinary(max)",
    "binary": "binary", "varbinary": "varbinary", "date": "date", "datetime": "datetime", "timestamp": "datetime", "time": "time",
    "year": "smallint", "json": "varchar(max)", "enum": "varchar(255)", "set": "varchar(255)",
}

# ERwin이 모델 타입마다 쓰는 내부 이름 3개(Name, Business Name, Native Business Name). 길이/스케일 자리는 {w}, {s}.
# 키: 타입/s(스케일 있음), 타입(길이 있음), 타입/0(길이 없음). ERwin 내보내기 파일에서 관찰한 값이다.
ERWIN_INTERNAL_NAMES = {
    "bigint/0": ("SQL_BIGINT", "bigint", "HUGE"), "binary": ("SQL_BINARY_{w}", "binary_{w}", "BINARY({w})"),
    "bit/0": ("SQL_BOOLEAN", "boolean", "SMALLINT"), "char": ("SQL_CHAR_{w}", "char_{w}", "CHAR({w})"),
    "date/0": ("SQL_DATE", "date", "INTERVAL"), "datetime/0": ("SQL_TIMESTAMP", "timestamp", "TIMESTAMP"),
    "datetime2": ("SQL_DATE_{w}", "date_{w}", "DATE"), "datetime2/0": ("SQL_DATE", "date", "DATE"),
    "decimal/s": ("SQL_DECIMAL_{w}_{s}", "decimal_{w}_{s}", "DECIMAL({w},{s})"), "float": ("SQL_FLOAT_{w}", "float_{w}", "FLOAT"),
    "int/0": ("SQL_INTEGER", "int", "INTEGER"), "nchar": ("SQL_NCHAR_{w}", "nchar_{w}", "NCHAR({w})"),
    "ntext/0": ("SQL_NCLOB", "nclob", "LONG TEXT"), "numeric": ("SQL_NUMERIC_{w}", "numeric_{w}", "NUMBER({w})"),
    "numeric/s": ("SQL_NUMERIC_{w}_{s}", "numeric_{w}_{s}", "NUMBER({w},{s})"), "nvarchar": ("SQL_NVARCHAR_{w}", "nvarchar_{w}", "NVARCHAR({w})"),
    "nvarchar(max)/0": ("SQL_NVARCHAR", "nvarchar", "NVARCHAR"), "smalldatetime/0": ("SQL_TIMESTAMP", "timestamp", "DATE"),
    "smallint/0": ("SQL_SMALLINT", "smallint", "SMALLINT"), "smallmoney/0": ("SQL_NUMERIC", "numeric", "MONEY"),
    "text/0": ("SQL_CLOB", "clob", "VARCHAR"), "time/0": ("SQL_TIME", "time", "TIME"), "tinyint/0": ("SQL_TINYINT", "tinyint", "BYTE"),
    "varbinary(max)/0": ("SQL_VARBINARY", "varbinary", "LARGE BINARY"), "varchar": ("SQL_VARCHAR_{w}", "varchar_{w}", "VARCHAR({w})"),
    "varchar(max)/0": ("SQL_VARCHAR", "varchar", "VARCHAR"), "xml/0": ("SQL_NLONGVARCHAR", "nlongvarchar", "LONG TEXT"),
}


def erwin_convert_type(type_in, length_in, source_dbms):
    """(타입, 길이) -> (DT, DU, DW, DX). 길이는 길이/정밀도를 표기하는 타입만 쓴다. MySQL 명세서는 타입 매핑표를 거친다."""
    t = str(type_in or "").strip().lower()
    mapped = ERWIN_TYPE_MAP_MYSQL.get(t, t) if source_dbms == "mysql" else t
    m = re.match(r"^([a-z0-9_]+)(?:\((max|\d+(?:\s*,\s*\d+)?)\))?$", mapped, re.I)
    base, explicit = (m.group(1).lower(), m.group(2)) if m else (mapped, None)
    length = explicit if explicit is not None else (None if length_in in (None, "") else str(length_in).strip())
    if explicit is None and base not in ERWIN_LENGTH_TYPES and base not in ERWIN_PRECISION_TYPES:
        length = None
    if length is not None and length.lower() == "max" and base in ERWIN_LENGTH_TYPES:
        return base + "(max)", base + "(max)", 0, 0
    if base in ERWIN_LENGTH_TYPES and length not in (None, ""):
        n = int(float(length))
        return base, f"{base}({n})", n, 0
    if base in ERWIN_PRECISION_TYPES and length not in (None, ""):
        parts = [int(float(x)) for x in str(length).replace(" ", "").split(",")]
        p, sc = parts[0], (parts[1] if len(parts) > 1 else 0)
        return base, (f"{base}({p},{sc})" if sc else f"{base}({p})"), p, sc
    return base, base, 0, 0


def erwin_internal_names(dt, dw, dx):
    key = dt + "/s" if dx > 0 else (dt if dw > 0 else dt + "/0")
    tpl = ERWIN_INTERNAL_NAMES.get(key)   # 길이 유무가 다른 규칙으로 대신하지 않는다(길이 없는 값에 {w} 규칙을 쓰면 'SQL_FLOAT_0' 같은 이름이 된다)
    if tpl is None:
        up = dt.upper().replace("(MAX)", "")
        tpl = (f"SQL_{up}", dt.replace("(max)", ""), up)
    return [x.format(w=dw, s=dx) for x in tpl]


def erwin_convert_default(default, base):
    if default is None:
        return None
    d = str(default).strip()
    if d == "" or d.upper() in ERWIN_IGNORE_DEFAULTS:
        return None
    if base.replace("(max)", "") in ERWIN_CHAR_LIKE:
        if (d.startswith("'") and d.endswith("'") and len(d) >= 2) or d.upper() in ERWIN_DEFAULT_FUNCTIONS:
            return d
        return "'" + d.replace("'", "''") + "'"
    return d


def read_spec_objects(path):
    """
    명세서의 테이블/뷰를 읽는다(열 위치는 머리글 이름으로 찾는다: 예전 문서도, 논리명 열이 있는 문서도 읽힌다).
    각 객체: {kind('T'|'V'), system, db, name, desc, logical(테이블 논리명), cols:[(id, pk, null, type, length, default, fk, desc, logical)]}
    FK 열 머리글이 'FK(제외)'인 블록의 FK 칸은 읽지 않는다.
    """
    wb = openpyxl.load_workbook(path, data_only=True)
    tables, views = [], []
    for ws in wb:
        if ws.title.startswith("Table Schema_"):
            kind, label, out = "T", "Table Name", tables
        elif ws.title.startswith("View Schema_"):
            kind, label, out = "V", "View Name", views
        else:
            continue
        cur, idx, label_row = None, {}, None
        for row in ws.iter_rows(values_only=True):
            a = row[0]
            if a == "System":
                cur = {"kind": kind, "system": row[1], "db": row[6] if len(row) > 6 else None, "cols": [], "logical": None}
                idx, label_row = {}, None
                out.append(cur)
            elif a == label and cur is not None:
                cur["name"], cur["desc"] = row[1], (row[6] if len(row) > 6 else None)
                label_row = row
            elif a == "Field ID":
                idx = {str(v).strip(): i for i, v in enumerate(row) if v is not None}
                li = idx.get(LOGICAL_NAME_HEADER)
                if cur is not None and kind == "T" and li is not None and label_row is not None and len(label_row) > li:
                    cur["logical"] = label_row[li]
                if "FK" not in idx:
                    idx["FK"] = idx.get("FK(제외)", 6)
                    idx["_fk_off"] = True
            elif a == "구조 요약(참고용)":
                continue
            elif cur is not None and a and "name" in cur:
                g = lambda h, d=None: (row[idx[h]] if h in idx and len(row) > idx[h] else d)
                fk = None if idx.get("_fk_off") else g("FK")
                cur["cols"].append((a, g("PK"), g("Null"), g("Type"), g("Length"), g("Default"), fk, g("Field Description"),
                                    g(LOGICAL_NAME_HEADER) if kind == "T" else None))
    return [t for t in tables if "name" in t], [v for v in views if "name" in v]


def erwin_parse_fk(text, multi_sep, rel_sep, ref_sep):
    """FK 칸 -> [(관계이름 또는 None, 부모 테이블, 부모 컬럼)]. 형식이 틀린 조각은 (None, None, 원문)."""
    out = []
    for part in [p.strip() for p in str(text).split(multi_sep) if p.strip()]:
        rel = None
        if rel_sep in part:
            rel, part = [x.strip() for x in part.split(rel_sep, 1)]
        if ref_sep not in part:
            out.append((None, None, part))
            continue
        pt, pc = part.rsplit(ref_sep, 1)
        out.append((rel, pt.strip(), pc.strip()))
    return out


def erwin_clear_data(ws):
    """머리글(1~3행)은 두고 데이터 행과 그 병합을 지운다."""
    for mr in list(ws.merged_cells.ranges):
        if mr.min_row >= ERWIN_FIRST_DATA_ROW:
            ws.unmerge_cells(str(mr))
        elif mr.max_row >= ERWIN_FIRST_DATA_ROW:
            raise RuntimeError(f"머리글에서 시작해 데이터 행으로 이어지는 병합: {mr}")
    ws.delete_rows(ERWIN_FIRST_DATA_ROW, max(ws.max_row, ERWIN_FIRST_DATA_ROW))


def erwin_to_shared_strings(path):
    """openpyxl이 셀 안에 직접 쓴 문자열(inlineStr)을 모든 시트에서 공유 문자열(xl/sharedStrings.xml)로 옮긴다(ERwin 내보내기 파일과 같은 저장 방식)."""
    import zipfile
    import xml.etree.ElementTree as ET
    NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ET.register_namespace("", NS)
    zin = zipfile.ZipFile(path)
    parts = {n: zin.read(n) for n in zin.namelist()}
    order = list(zin.namelist())
    zin.close()
    index, strings, total = {}, [], 0
    for name in sorted(n for n in parts if re.match(r"xl/worksheets/sheet\d+\.xml$", n)):
        root = ET.fromstring(parts[name])
        for c in root.iter(f"{{{NS}}}c"):
            if c.get("t") != "inlineStr":
                continue
            is_el = c.find(f"{{{NS}}}is")
            t_el = is_el.find(f"{{{NS}}}t") if is_el is not None else None
            text = (t_el.text or "") if t_el is not None else ""
            if text not in index:
                index[text] = len(strings)
                strings.append(text)
            total += 1
            c.set("t", "s")
            if is_el is not None:
                c.remove(is_el)
            ET.SubElement(c, f"{{{NS}}}v").text = str(index[text])
        parts[name] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    sst = ET.Element(f"{{{NS}}}sst", {"count": str(total), "uniqueCount": str(len(strings))})
    for text in strings:
        si = ET.SubElement(sst, f"{{{NS}}}si")
        t = ET.SubElement(si, f"{{{NS}}}t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = text
    parts["xl/sharedStrings.xml"] = ET.tostring(sst, encoding="utf-8", xml_declaration=True)
    ct = parts["[Content_Types].xml"].decode("utf-8")
    if "sharedStrings" not in ct:
        parts["[Content_Types].xml"] = ct.replace("</Types>", '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>').encode("utf-8")
    rels = parts["xl/_rels/workbook.xml.rels"].decode("utf-8")
    if "sharedStrings" not in rels:
        parts["xl/_rels/workbook.xml.rels"] = rels.replace("</Relationships>", '<Relationship Id="rIdSharedStrings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>').encode("utf-8")
    order.append("xl/sharedStrings.xml")
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in order:
            zout.writestr(n, parts[n])
    os.replace(tmp, path)


def erwin_build(spec_path, template_path, out_path, source_dbms, view_pk=None):
    """
    명세서 -> ERwin 표준 엑셀. view_pk: {뷰 이름(소문자): [컬럼...]} (뷰가 FK 부모일 때 모델용 엔티티의 PK, 지정이 없으면 FK가 참조하는 첫 컬럼).
    반환: {"entities", "columns", "relationships", "fk_excluded", "model", "report": {항목: [행...]}}
    """
    from collections import OrderedDict, defaultdict
    import uuid as _uuid
    from openpyxl.utils import column_index_from_string as CI
    fk = RUNTIME["fk"]
    multi_sep, rel_sep, ref_sep = fk["multi_sep"], fk["relation_sep"], fk["ref_sep"]
    view_pk = view_pk or {}
    tables, views = read_spec_objects(spec_path)
    if not tables:
        raise ValueError("명세서에서 'Table Schema_' 시트의 테이블을 찾지 못했습니다(2번 메뉴 전체 생성 결과인지 확인하세요).")
    n_catalogs = len({t["db"] for t in tables if t["db"]})
    use_cat_pkg = n_catalogs > 1   # 카탈로그가 둘 이상일 때만 DB 이름을 패키지 2단계에 넣는다(같은 이름의 테이블이 카탈로그마다 있어도 유일해짐)
    system = next((t["system"] for t in tables if t["system"]), "Model")
    model = str(system).strip() or "Model"
    package = model
    report = defaultdict(list)

    objs, by_name = {}, defaultdict(list)
    for o in tables + views:
        o["id"] = (o["kind"], o["db"], o["name"])
        objs[o["id"]] = o
        by_name[o["name"].lower()].append(o)

    def resolve(child, pname):
        """부모 이름 -> 엔티티: 테이블 우선, 같은 카탈로그 우선, 그다음 유일한 후보."""
        cands = by_name.get(pname.lower(), [])
        for pool in ([c for c in cands if c["kind"] == "T"], [c for c in cands if c["kind"] == "V"]):
            same = [c for c in pool if c["db"] == child["db"]]
            if same:
                return same[0]
            if pool:
                if len(pool) > 1:
                    report["모호한 부모(여러 카탈로그에 같은 이름)"].append((child["name"], pname, ", ".join(str(c["db"]) for c in pool)))
                return pool[0]
        return None

    # ---- FK 칸 -> 관계 후보 ----
    rels = []
    for o in tables + views:
        groups = OrderedDict()
        for (cid, pk, nul, typ, ln, dflt, fkv, desc, lg) in o["cols"]:
            if fkv in (None, "") or not str(fkv).strip():
                continue
            for rel, pt, pc in erwin_parse_fk(fkv, multi_sep, rel_sep, ref_sep):
                if pt is None:
                    report["제외된 FK"].append((o["db"], o["name"], cid, str(fkv), f"형식 오류: {pc}"))
                    continue
                parent = resolve(o, pt)
                if parent is None:
                    report["제외된 FK"].append((o["db"], o["name"], cid, f"{pt}{ref_sep}{pc}", "부모가 이 명세서에 없음(다른 DB 명세서의 테이블일 수 있음)"))
                    continue
                if pc.lower() not in {c[0].lower() for c in parent["cols"]}:
                    report["제외된 FK"].append((o["db"], o["name"], cid, f"{pt}{ref_sep}{pc}", "부모에 그 컬럼이 없음"))
                    continue
                pc_real = next(c[0] for c in parent["cols"] if c[0].lower() == pc.lower())
                key = (rel, parent["id"]) if rel else (None, parent["id"], len(groups))   # 관계이름이 같으면 한 관계(복합 FK), 없으면 FK 하나가 관계 하나
                g_ = groups.setdefault(key, {"child": o, "parent": parent, "child_cols": [], "parent_cols": [], "rel": rel})
                g_["child_cols"].append(cid)
                g_["parent_cols"].append(pc_real)
        rels.extend(groups.values())

    # ---- 복합 FK 묶기: 같은 자식이 같은 부모를 가리키는 FK 칸들이 부모 복합 PK 전체와 정확히 일치하면 관계 하나(복합)로 ----
    by_pair = OrderedDict()
    for i, rel_ in enumerate(rels):
        if len(rel_["child_cols"]) == 1 and rel_["rel"] is None:
            by_pair.setdefault((rel_["child"]["id"], rel_["parent"]["id"]), []).append(i)
    drop, merged_at = set(), {}
    for (cid_, pid_), idxs in by_pair.items():
        parent_ = objs[pid_]
        pk_ = [c[0] for c in parent_["cols"] if c[1] == "PK"]
        if len(pk_) < 2 or len(idxs) < 2:
            continue
        pcols = [rels[i]["parent_cols"][0] for i in idxs]
        if len(idxs) == len(pk_) and set(pcols) == set(pk_):
            order = sorted(idxs, key=lambda i: pk_.index(rels[i]["parent_cols"][0]))
            merged_at[idxs[0]] = {"child": rels[idxs[0]]["child"], "parent": parent_, "rel": None,
                                  "child_cols": [rels[i]["child_cols"][0] for i in order], "parent_cols": [rels[i]["parent_cols"][0] for i in order]}
            drop.update(idxs[1:])
            report["복합 FK로 묶음"].append((rels[idxs[0]]["child"]["db"], rels[idxs[0]]["child"]["name"], ", ".join(merged_at[idxs[0]]["child_cols"]), parent_["name"], ", ".join(pk_)))
    rels = [merged_at.get(i, rel_) for i, rel_ in enumerate(rels) if i not in drop]

    # ---- 부모 복합 PK의 일부 컬럼만 참조하는 관계: ERwin 관계는 부모 키 전체를 참조해야 하므로(아니면 가져올 때 일관성 오류) 제외한다 ----
    kept = []
    for rel_ in rels:
        p_ = rel_["parent"]
        pk_p = [c[0] for c in p_["cols"] if c[1] == "PK"] if p_["kind"] == "T" else []
        if len(pk_p) > 1 and set(rel_["parent_cols"]) < set(pk_p):
            report["복합 PK의 일부만 참조(관계에서 제외)"].append((rel_["child"]["db"], rel_["child"]["name"], ", ".join(rel_["child_cols"]), p_["name"], ", ".join(pk_p), ", ".join(rel_["parent_cols"])))
            continue
        kept.append(rel_)
    rels = kept

    # ---- 뷰 엔티티: 관계에 쓰이는 뷰만 모델용 엔티티로 만든다(뷰에는 PK가 없어서 config의 erwin_view_pk 또는 FK가 참조하는 첫 컬럼을 PK로) ----
    need_views = OrderedDict()
    for r_ in rels:
        for o in (r_["child"], r_["parent"]):
            if o["kind"] == "V":
                need_views[o["id"]] = o
    entities = list(tables) + list(need_views.values())
    ent_ids = {en["id"] for en in entities}
    rels = [r_ for r_ in rels if r_["child"]["id"] in ent_ids and r_["parent"]["id"] in ent_ids]

    for en in entities:
        if en["kind"] == "T":
            en["pk"] = [c[0] for c in en["cols"] if c[1] == "PK"]
        else:
            referenced = []
            for r_ in rels:
                if r_["parent"] is en:
                    for c in r_["parent_cols"]:
                        if c not in referenced:
                            referenced.append(c)
            en["pk"] = view_pk.get(en["name"].lower()) or (referenced[:1] if referenced else [])
            report["모델용 테이블(뷰에서 만듦)"].append((en["db"], en["name"], ", ".join(en["pk"]), ", ".join(c for c in referenced if c not in en["pk"])))
        en["ak"] = {}
    for r_ in rels:
        p = r_["parent"]
        if set(c.lower() for c in r_["parent_cols"]) != set(c.lower() for c in p["pk"]):
            for c in r_["parent_cols"]:
                if c not in p["ak"] and c not in p["pk"]:
                    p["ak"][c] = ERWIN_AK_NAME_TEMPLATE.format(table=p["name"], column=c)
    for en in entities:
        for c, nm in en["ak"].items():
            report["대체키(AK) 지정"].append((en["db"], en["name"], c, nm))

    # ---- 스키마: 같은 이름이 여러 카탈로그에 있으면 첫 번째 외의 것은 카탈로그 이름을 스키마로 쓴다 ----
    schema_of = {en["id"]: ERWIN_SCHEMA for en in entities}
    first_by_name = {}
    for en in entities:
        k_ = en["name"].lower()
        if k_ in first_by_name and en["db"] and first_by_name[k_]["db"] != en["db"]:
            schema_of[en["id"]] = en["db"]
            report["스키마 충돌 처리(같은 이름이 다른 카탈로그에도 있음)"].append((en["db"], en["name"], en["db"], first_by_name[k_]["db"]))
        else:
            first_by_name.setdefault(k_, en)

    # ---- 양식 열기, 서식 기억, 데이터 지우기 ----
    wb = openpyxl.load_workbook(template_path)
    for need in ("Models", "Relationships"):
        if need not in wb.sheetnames:
            raise ValueError(f"ERwin 양식 파일에 '{need}' 시트가 없습니다(시트: {wb.sheetnames}).")
    styles = {}
    for name in ("Models", "Relationships"):
        ws_ = wb[name]
        styles[name] = {}
        for c in range(1, ws_.max_column + 1):
            try:
                styles[name][c] = copy(ws_.cell(row=ERWIN_FIRST_DATA_ROW, column=c)._style)
            except Exception:
                pass
    for ws_ in wb:
        erwin_clear_data(ws_)

    def put(sheet, r, col, value):
        if value is None or value == "":
            return
        cell = wb[sheet].cell(row=r, column=CI(col))
        cell.value = str(value)
        cell.data_type = "s"   # '=' 로 시작하는 값이 수식으로 저장되지 않게 문자열로 고정
        if CI(col) in styles.get(sheet, {}):
            cell._style = copy(styles[sheet][CI(col)])

    r = ERWIN_FIRST_DATA_ROW
    stats = {"entities": 0, "columns": 0, "relationships": 0}
    entity_pkg2 = {}
    blank_tables, blank_cols = [], 0
    for en in entities:
        stats["entities"] += 1
        # 논리 이름(Business Name): 명세서의 Logical Name. 비어 있으면 영문 물리 이름(이 변환에서만 채운다)
        biz = _logical_text(en.get("logical")) or en["name"]
        if en["kind"] == "T" and not _logical_text(en.get("logical")):
            blank_tables.append(en)
        pk_name = ERWIN_PK_NAME_TEMPLATE.format(table=en["name"])
        pkset = [c.lower() for c in en["pk"]]
        for i, col in enumerate(en["cols"]):
            cid, pk, nul, typ, ln, dflt, fkv, desc, lg = col
            if i == 0:
                put("Models", r, "A", model); put("Models", r, "B", ERWIN_DBMS_TYPE); put("Models", r, "C", package)
                if use_cat_pkg and en["db"]:
                    put("Models", r, "D", en["db"])
                put("Models", r, "K", schema_of[en["id"]]); put("Models", r, "L", ERWIN_SUBJECT_AREA)
                put("Models", r, "M", en["name"]); put("Models", r, "P", biz)
                put("Models", r, "R", en.get("desc"))   # 설명은 Comment 칸에만(Description 칸은 쓰지 않는다)
            cbiz = _logical_text(lg) or cid
            if en["kind"] == "T" and not _logical_text(lg):
                blank_cols += 1
            put("Models", r, "AJ", cid); put("Models", r, "AK", cbiz)
            put("Models", r, "AM", desc)
            put("Models", r, "AN", i + 1)
            is_pk = cid.lower() in pkset
            if is_pk:
                put("Models", r, "AO", pk_name)
                put("Models", r, "AX", f"{pk_name} ({pkset.index(cid.lower()) + 1} Asc)")
            if cid in en["ak"]:
                put("Models", r, "AP", en["ak"][cid])
            put("Models", r, "BM", ERWIN_NULL_YES if (nul != "NN" and not is_pk) else ERWIN_NULL_NO)
            dt, du, dw, dx = erwin_convert_type(typ, ln, source_dbms)
            put("Models", r, "BN", erwin_convert_default(dflt, dt))
            put("Models", r, "DT", dt); put("Models", r, "DU", du); put("Models", r, "DW", dw); put("Models", r, "DX", dx)
            dr, ds, dv = erwin_internal_names(dt, dw, dx)
            put("Models", r, "DR", dr); put("Models", r, "DS", ds); put("Models", r, "DV", dv)
            r += 1
            stats["columns"] += 1
        entity_pkg2[en["id"]] = en["db"] if (use_cat_pkg and en["db"]) else None
    if blank_tables or blank_cols:
        report["논리명이 비어 있어 물리 이름을 쓴 항목(요약)"].append((f"테이블 {len(blank_tables)}개", f"컬럼 {blank_cols}개", "명세서의 Logical Name 열을 채우면 ERwin의 Business Name으로 들어갑니다"))
    for en in blank_tables[:500]:
        report["논리명이 비어 있는 테이블"].append((en["db"], en["name"]))

    # ---- Relationships 시트 ----
    rr = ERWIN_FIRST_DATA_ROW
    col_meta = {(en["id"], c[0].lower()): c for en in entities for c in en["cols"]}
    for n, rel in enumerate(rels, 1):
        ch, pa = rel["child"], rel["parent"]
        ch_pk = {c.lower() for c in ch["pk"]}
        identifying = all(c.lower() in ch_pk for c in rel["child_cols"])
        optional = any((col_meta[(ch["id"], c.lower())][2] != "NN") and (c.lower() not in ch_pk) for c in rel["child_cols"])
        put("Relationships", rr, "A", model); put("Relationships", rr, "B", package)
        put("Relationships", rr, "J", package)
        if entity_pkg2[pa["id"]]:
            put("Relationships", rr, "K", entity_pkg2[pa["id"]])
        put("Relationships", rr, "R", "" if schema_of[pa["id"]] == ERWIN_SCHEMA else schema_of[pa["id"]])
        put("Relationships", rr, "S", pa["name"]); put("Relationships", rr, "T", ", ".join(rel["parent_cols"]))
        put("Relationships", rr, "X", ERWIN_REL_SOURCE_OPTIONAL if optional else ERWIN_REL_SOURCE_REQUIRED)
        put("Relationships", rr, "Z", ERWIN_REL_IDENTIFYING if identifying else ERWIN_REL_NON_IDENTIFYING)
        guid = str(_uuid.uuid5(_uuid.NAMESPACE_URL, f"{model}|{pa['db']}.{pa['name']}|{','.join(rel['parent_cols'])}|{ch['db']}.{ch['name']}|{','.join(rel['child_cols'])}")).upper()
        put("Relationships", rr, "AA", "{" + guid + "}+0")
        put("Relationships", rr, "AB", ERWIN_REL_NAME_TEMPLATE.format(n=n))
        put("Relationships", rr, "AZ", ERWIN_REL_DEST)
        put("Relationships", rr, "BD", ", ".join(rel["child_cols"]))
        put("Relationships", rr, "BE", ERWIN_REL_FK_NAME_TEMPLATE.format(n=n))
        put("Relationships", rr, "BF", ch["name"])
        put("Relationships", rr, "BG", "" if schema_of[ch["id"]] == ERWIN_SCHEMA else schema_of[ch["id"]])
        if entity_pkg2[ch["id"]]:
            put("Relationships", rr, "BN", entity_pkg2[ch["id"]])
        put("Relationships", rr, "BO", package)
        if pa is ch:
            report["자기 참조 관계"].append((ch["db"], ch["name"], ", ".join(rel["child_cols"]), ", ".join(rel["parent_cols"])))
        rr += 1
        stats["relationships"] += 1
    save_workbook_logged(wb, out_path)
    erwin_to_shared_strings(out_path)
    stats["fk_excluded"] = len(report["제외된 FK"])
    stats["report"] = dict(report)
    stats["model"] = model
    return stats


def erwin_write_report(stats, path, spec_name):
    """변환 리포트 엑셀(제외된 FK, 복합 FK, 대체키, 뷰에서 만든 모델용 테이블, 논리명이 빈 항목 등)을 쓴다."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "요약"
    ws.append(["명세서", spec_name]); ws.append(["모델 이름", stats["model"]])
    ws.append(["엔티티(테이블+모델용 뷰)", stats["entities"]]); ws.append(["컬럼", stats["columns"]]); ws.append(["관계", stats["relationships"]])
    ws.append(["제외된 FK 칸", stats["fk_excluded"]]); ws.append([])
    ws.append(["리포트 항목", "건수"])
    for k, v in stats["report"].items():
        ws.append([k, len(v)])
    ws.column_dimensions["A"].width = 52; ws.column_dimensions["B"].width = 40
    for name, rows in stats["report"].items():
        sheet = wb.create_sheet(sanitize_sheet_name(name[:28]))
        for row in rows:
            sheet.append([("" if v is None else str(v)) for v in row])
        for col in "ABCDEF":
            sheet.column_dimensions[col].width = 34
    save_workbook_logged(wb, path)


def run_erwin_export():
    set_menu("5번 메뉴(ERwin 등록용 엑셀)")
    set_stage("입력")
    print("=== ERwin 등록용 엑셀 추출 (명세서 Excel -> ERwin 표준 엑셀) ===")
    print("--- 명세서를 만든 DB 종류 선택 ---")
    print("  1: MS SQL Server")
    print("  2: MySQL (타입을 SQL Server 어휘로 바꿔서 모델에 넣습니다)")
    default_choice = "2" if load_config()["dbms"] == "mysql" else "1"
    engine = "mysql" if ask("선택", default_choice).strip() == "2" else "mssql"
    config = load_config(engine=engine)
    apply_config(config)
    input_file = ask("분석할 엑셀 파일명", RUNTIME["reflect_input_file"])
    input_path = resolve_path(input_file)
    template_path = resolve_path(RUNTIME["erwin_template_file"])
    if not os.path.exists(input_path):
        report_error(f"파일을 찾을 수 없습니다: {input_path}", extra_lines=["입력 파일 상태: " + describe_file_facts(input_path)], file=input_path)
        return
    if not os.path.exists(template_path):
        report_error(f"ERwin 양식 파일을 찾을 수 없습니다: {template_path}", hints=["erwin_template.xlsx를 exe와 같은 폴더에 두세요(config.ini의 erwin_template_file)"], file=template_path)
        return
    stem = os.path.splitext(os.path.basename(input_path))[0]
    out_name, report_name = f"{sanitize_filename(stem)}_ERwin.xlsx", f"{sanitize_filename(stem)}_ERwin_리포트.xlsx"
    view_pk, bad_items = parse_erwin_view_pk(RUNTIME["erwin_view_pk"])
    set_stage("ERwin 변환", file=input_path)
    try:
        stats = erwin_build(input_path, template_path, resolve_path(out_name), engine, view_pk)
    except Exception as e:
        report_error("ERwin 엑셀 변환 중 오류", exc=e, extra_lines=["명세서 상태: " + describe_file_facts(input_path), "양식 상태: " + describe_file_facts(template_path)],
                     hints=xlsx_open_hints(input_path, e) if not isinstance(e, ValueError) else [], file=input_path)
        return
    set_stage("리포트 저장", file=report_name)
    try:
        erwin_write_report(stats, resolve_path(report_name), os.path.basename(input_path))
    except Exception as e:
        report_error("변환 리포트 저장 실패(ERwin 엑셀은 만들어졌습니다)", exc=e, file=report_name)
        report_name = None
    print(f"\n완료: {out_name} 생성됨. (엔티티 {stats['entities']}개 / 컬럼 {stats['columns']}개 / 관계 {stats['relationships']}개)")
    rep = stats["report"]
    for key in ("제외된 FK", "복합 PK의 일부만 참조(관계에서 제외)", "복합 FK로 묶음", "모델용 테이블(뷰에서 만듦)", "대체키(AK) 지정", "스키마 충돌 처리(같은 이름이 다른 카탈로그에도 있음)", "모호한 부모(여러 카탈로그에 같은 이름)"):
        if rep.get(key):
            print(f"  [참고] {key}: {len(rep[key])}건")
    if rep.get("논리명이 비어 있어 물리 이름을 쓴 항목(요약)"):
        print("  [참고] 논리명이 비어 있는 항목은 영문 물리 이름을 Business Name으로 썼습니다: " + " / ".join(rep["논리명이 비어 있어 물리 이름을 쓴 항목(요약)"][0][:2]))
    if report_name:
        print(f"  변환 리포트: {report_name}")


DEFAULT_MENU_CHOICE = "2"


def main():
    print("=== DB 테이블/프로시저 명세서 도구 ===")
    print("  1: 설명 수정 스크립트 생성 (대상 이름 지정 -> 설명만 입력하면 되는 SQL)")
    print("  2: 명세서 생성 (DB -> Excel)")
    print("  3: 설명 반영 SQL 생성 (Excel -> SQL)")
    print("  4: 테이블/뷰 FK 초기화 SQL 생성 (이름 지정 -> SQL)")
    print("  5: ERwin 등록용 엑셀 추출 (명세서 Excel -> ERwin 표준 엑셀)")
    choice = ask("작업 선택", DEFAULT_MENU_CHOICE).strip()

    if choice == "1":
        run_edit_description()
    elif choice == "3":
        run_generate_description_sql()
    elif choice == "4":
        run_fk_reset()
    elif choice == "5":
        run_erwin_export()
    else:
        run_generate_schema()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log_error("처리되지 않은 예외로 작업이 중단됨", exc=e)   # 스택 전체와 단계/대상, 실행 환경을 오류 로그에 남긴다
        print(f"[오류] {e}")
    error_log_summary()
    input("\n종료하려면 Enter 키를 누르세요...")
