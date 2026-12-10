"""Convert legacy Office inputs only in a bounded OS sandbox."""

import json
import os
import shutil
import signal
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import olefile  # type: ignore[import-untyped]

APPLICATION = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
SANDBOX = Path("/usr/bin/sandbox-exec")
MAX_OUTPUT = 16 * 1024 * 1024
MAX_RSS_KIB = 768 * 1024
TIMEOUT = 20
FILTERS = {
    "doc": ("MS Word 97", "docx:Office Open XML Text"),
    "ppt": ("MS PowerPoint 97", "pptx:Impress MS PowerPoint 2007 XML"),
}
PROFILE = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry">
  <item oor:path="/org.openoffice.Office.Common/Security/Scripting">
    <prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>
  </item>
  <item oor:path="/org.openoffice.Office.Writer/Content/Update">
    <prop oor:name="Link" oor:op="fuse"><value>0</value></prop>
  </item>
</oor:items>
"""


class OfficeError(ValueError):
    """A safe, externally reportable Office preparation reason."""


def validate_compound_office(raw: bytes, content_format: str) -> None:
    """Recognize password-to-open flags without sending encrypted data to Office."""
    try:
        with olefile.OleFileIO(BytesIO(raw), raise_defects=olefile.DEFECT_INCORRECT) as package:
            if package.exists("EncryptedPackage") and package.exists("EncryptionInfo"):
                raise OfficeError("encrypted_content")
            if content_format == "doc":
                with package.openstream("WordDocument") as word:
                    header = word.read(12)
                if len(header) != 12 or header[:2] != b"\xec\xa5":
                    raise OfficeError("corrupt_content")
                if int.from_bytes(header[10:12], "little") & 0x0100:
                    raise OfficeError("encrypted_content")
            elif content_format == "ppt":
                if not package.exists("PowerPoint Document"):
                    raise OfficeError("corrupt_content")
                with package.openstream("Current User") as user:
                    current = user.read(16)
                if len(current) != 16:
                    raise OfficeError("corrupt_content")
                token = int.from_bytes(current[12:16], "little")
                if token == 0xF3D1C4DF:
                    raise OfficeError("encrypted_content")
                if token != 0xE391C05F:
                    raise OfficeError("corrupt_content")
            else:
                raise OfficeError("corrupt_content")
    except OSError, IndexError, TypeError:
        raise OfficeError("corrupt_content") from None


def _converter() -> tuple[Path, Path]:
    if sys.platform != "darwin" or not SANDBOX.is_file():
        raise OfficeError("parser_unavailable")
    configured = os.environ.get("RPB_OFFICE_SOFFICE")
    discovered = APPLICATION if APPLICATION.is_file() else shutil.which("soffice")
    binary = Path(configured or discovered or APPLICATION).resolve()
    application = next((p for p in binary.parents if p.suffix == ".app"), None)
    if application is None or not binary.is_file() or not os.access(binary, os.X_OK):
        raise OfficeError("parser_unavailable")
    return binary, application


def _policy(root: Path, application: Path) -> str:
    reads = (root, application, Path("/usr"), Path("/System"), Path("/Library/Apple"))
    paths = " ".join("(subpath " + json.dumps(str(path)) + ")" for path in reads)
    return (
        "(version 1)(deny default)(allow process-exec)(allow sysctl-read)"
        "(allow file-read-metadata)"
        f'(allow file-read* {paths} (literal "/") (literal "/dev/null") '
        '(literal "/dev/random") (literal "/dev/urandom"))'
        f'(allow file-write* (subpath {json.dumps(str(root))}) (literal "/dev/null"))'
    )


def _monitor(process: subprocess.Popen[bytes]) -> None:
    deadline = monotonic() + TIMEOUT
    while process.poll() is None:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise OfficeError("safety_limit")
        try:
            process.wait(timeout=min(0.25, remaining))
        except subprocess.TimeoutExpired:
            result = subprocess.run(
                ["/bin/ps", "-A", "-o", "pgid=", "-o", "rss="],
                capture_output=True,
                text=True,
                timeout=1,
                check=True,
            )
            rss = sum(
                int(memory)
                for line in result.stdout.splitlines()
                if len(fields := line.split()) == 2
                for group, memory in [fields]
                if group == str(process.pid)
            )
            if rss > MAX_RSS_KIB:
                raise OfficeError("safety_limit")


def convert_legacy_office(raw: bytes, content_format: str) -> bytes:
    executable, application = _converter()
    input_filter, output_filter = FILTERS[content_format]
    with TemporaryDirectory(prefix="rpb-office-") as directory:
        root = Path(directory).resolve()
        source, output = root / f"sample.{content_format}", root / f"sample.{content_format}x"
        user = root / "profile/user"
        user.mkdir(parents=True)
        (user / "registrymodifications.xcu").write_text(PROFILE, encoding="utf-8")
        source.write_bytes(raw)
        # The file/CPU limits also apply to any helpers started by the converter.
        command = [
            str(SANDBOX),
            "-p",
            _policy(root, application),
            "/bin/sh",
            "-c",
            'ulimit -f "$1" && ulimit -t "$2" && shift 2 && exec "$@"',
            "office",
            str(MAX_OUTPUT // 512),
            str(TIMEOUT),
            str(executable),
            f"-env:UserInstallation={(root / 'profile').as_uri()}",
            "--headless",
            "--norestore",
            "--nolockcheck",
            f"--infilter={input_filter}",
            "--convert-to",
            output_filter,
            "--outdir",
            str(root),
            str(source),
        ]
        try:
            with subprocess.Popen(
                command,
                cwd=root,
                env={
                    "PATH": "/usr/bin:/bin",
                    "HOME": str(root),
                    "TMPDIR": str(root),
                    "LANG": "en_US.UTF-8",
                },
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            ) as child:
                try:
                    _monitor(child)
                finally:
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
        except OSError, subprocess.SubprocessError:
            raise OfficeError("parser_unavailable") from None
        if child.returncode in {-signal.SIGXFSZ, -signal.SIGXCPU}:
            raise OfficeError("safety_limit")
        if not output.is_file() or output.is_symlink():
            raise OfficeError("corrupt_content")
        with output.open("rb") as stream:
            data = stream.read(MAX_OUTPUT + 1)
        if len(data) > MAX_OUTPUT:
            raise OfficeError("safety_limit")
        if child.returncode or not data:
            raise OfficeError("corrupt_content")
        return data
