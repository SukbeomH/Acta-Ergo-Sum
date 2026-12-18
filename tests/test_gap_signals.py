from acta.portfolio.gap_signals import inspect_changes


def file(diff, name="SecretPrivate.py"):
    return dict(filename=name, patch="@@ -1 +1 @@ SecretPrivate\n" + diff)


def test_operations_are_ordered_and_redacted():
    data = inspect_changes([
        file("-f.close()\n+x = tempfile.mkdtemp()\n+finally:\n+    shutil.rmtree(x)\n"
             "@@ -5 +8 @@\n+target.mkdir()\n+except OSError:\n+    return None"),
        file("+assert secret", "tests/test_secret.py"), file("+run()"),
    ])
    assert data == dict(file_indices=[0, 2], test_indices=[1], signals=[
        dict(index=0, before=["자원 닫기"], after=["임시 디렉터리 생성", "종료 처리", "디렉터리 트리 삭제 시도"]),
        dict(index=0, before=[], after=["디렉터리 생성", "운영체제 오류 처리", "값 없음 반환"]),
    ])


def test_ignore_noise_and_do_not_infer_from_strings():
    result = inspect_changes([
        file("+ # os.replace(a, b)\n+   "), file("+raise Error()", "not_source.md"),
        file("+// assert ok", "index.test.ts"), file("+old()  # db.rollback()"),
        file('+"""secret\n+raise Exception()\n+"""'), file("+msg = 'tempfile.mkdtemp()'"),
        file("-x.close()\n+y.close()"), file("-old()"), None, {},
    ])
    assert result == dict(file_indices=[3, 5, 6], test_indices=[], signals=[])


def test_validation_and_guard_cues():
    row = inspect_changes([file("+if not x or x in seen:\n+    continue\n"
                                "+if not math.isfinite(x):\n+    db.rollback()\n+    raise ValueError()")])
    assert row["signals"][0]["after"] == [
        "빈 값 또는 기존 항목 검사", "다음 항목 진행", "유한성 검사", "롤백 시도", "예외 발생"]
