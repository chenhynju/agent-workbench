"""Fixed system-Python UNO entrypoint; private pipe and no generated code."""

import json
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path
from xml.etree import ElementTree


def main():
    import uno
    from com.sun.star.beans import PropertyValue
    from com.sun.star.document.MacroExecMode import NEVER_EXECUTE
    from com.sun.star.document.UpdateDocMode import NO_UPDATE

    source, target, report = map(lambda value: Path(value).resolve(), sys.argv[1:4])
    profile = target.parent / ("uno-profile-" + uuid.uuid4().hex)
    pipe = "wb_" + uuid.uuid4().hex
    process = subprocess.Popen(
        [
            "libreoffice",
            f"-env:UserInstallation={profile.as_uri()}",
            "--headless",
            "--nologo",
            "--nodefault",
            "--norestore",
            f"--accept=pipe,name={pipe};urp;StarOffice.ServiceManager",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    document, desktop = None, None
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        context = None
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                context = resolver.resolve(f"uno:pipe,name={pipe};urp;StarOffice.ComponentContext")
                break
            except Exception:
                if process.poll() is not None:
                    raise ValueError("Office排版进程启动失败") from None
                time.sleep(0.15)
        if context is None:
            raise ValueError("Office排版连接超时")
        desktop = context.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", context)

        def prop(name, value):
            result = PropertyValue()
            result.Name, result.Value = name, value
            return result

        document = desktop.loadComponentFromURL(
            source.as_uri(),
            "_blank",
            0,
            (
                prop("Hidden", True),
                prop("ReadOnly", False),
                prop("MacroExecutionMode", NEVER_EXECUTE),
                prop("UpdateDocMode", NO_UPDATE),
            ),
        )
        if document is None:
            raise ValueError("Office不能打开文档")
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        with zipfile.ZipFile(source) as archive:
            settings = ElementTree.fromstring(archive.read("word/settings.xml"))
            body = ElementTree.fromstring(archive.read("word/document.xml"))
        odd_even = settings.find(namespace + "evenAndOddHeaders")
        same_sides = odd_even is None or odd_even.get(namespace + "val", "true") in {"false", "0", "off"}
        first_different = any(
            node.get(namespace + "val", "true") not in {"false", "0", "off"}
            for node in body.iter(namespace + "titlePg")
        )
        page_styles = document.getStyleFamilies().getByName("PageStyles")
        for style_name in page_styles.getElementNames():
            style = page_styles.getByName(style_name)
            if same_sides:
                style.setPropertyValue("HeaderIsShared", True)
                style.setPropertyValue("FooterIsShared", True)
            if not first_different:
                style.setPropertyValue("FirstIsShared", True)
        document.refresh()
        indexes = document.getDocumentIndexes()
        for index in range(indexes.getCount()):
            indexes.getByIndex(index).update()
        document.getTextFields().refresh()
        controller = document.getCurrentController()
        cursor = controller.getViewCursor()
        cursor.jumpToLastPage()
        pages = cursor.getPage()
        document.storeAsURL(
            target.as_uri(), (prop("FilterName", "Office Open XML Text"), prop("Overwrite", True))
        )
        document.storeToURL(
            target.with_suffix(".pdf").as_uri(),
            (prop("FilterName", "writer_pdf_Export"), prop("Overwrite", True)),
        )
        report.write_text(
            json.dumps(
                {
                    "status": "updated_by_libreoffice",
                    "indexes": indexes.getCount(),
                    "pages": pages,
                    "microsoft_word_validation": "unverified",
                }
            ),
            encoding="utf-8",
        )
    finally:
        if document is not None:
            document.close(True)
        if desktop is not None:
            desktop.terminate()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    main()
