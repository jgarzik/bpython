"""Tests for the native _codecs module, codecs registry, and encodings."""

import _codecs
import codecs
import encodings


def assert_raises(exc_type, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc_type as e:
        return e
    except Exception as e:
        raise AssertionError(
            f"expected {exc_type.__name__}, got {type(e).__name__}: {e}"
        )
    raise AssertionError(f"expected {exc_type.__name__}, nothing raised")


def test_exports():
    expected = [
        "ascii_decode", "ascii_encode",
        "charmap_build", "charmap_decode", "charmap_encode",
        "decode", "encode",
        "escape_decode", "escape_encode",
        "latin_1_decode", "latin_1_encode",
        "lookup", "lookup_error",
        "raw_unicode_escape_decode", "raw_unicode_escape_encode",
        "readbuffer_encode",
        "register", "register_error",
        "unicode_escape_decode", "unicode_escape_encode",
        "unregister",
        "utf_16_be_decode", "utf_16_be_encode",
        "utf_16_decode", "utf_16_encode", "utf_16_ex_decode",
        "utf_16_le_decode", "utf_16_le_encode",
        "utf_32_be_decode", "utf_32_be_encode",
        "utf_32_decode", "utf_32_encode", "utf_32_ex_decode",
        "utf_32_le_decode", "utf_32_le_encode",
        "utf_7_decode", "utf_7_encode",
        "utf_8_decode", "utf_8_encode",
    ]
    for name in expected:
        assert hasattr(_codecs, name), f"missing _codecs.{name}"
        assert callable(getattr(_codecs, name))


def test_utf8():
    assert _codecs.utf_8_encode("hello") == (b"hello", 5)
    assert _codecs.utf_8_encode("caf\xe9\U0001f600", None) == (
        b"caf\xc3\xa9\xf0\x9f\x98\x80", 5
    )
    assert _codecs.utf_8_encode("\ud800", "surrogatepass") == (
        b"\xed\xa0\x80", 1
    )
    assert _codecs.utf_8_encode("\udc80", "surrogateescape") == (b"\x80", 1)
    assert_raises(UnicodeEncodeError, _codecs.utf_8_encode, "\ud800")
    assert_raises(TypeError, _codecs.utf_8_encode, b"bytes")

    assert _codecs.utf_8_decode(b"hello") == ("hello", 5)
    assert _codecs.utf_8_decode(b"hello", None, True) == ("hello", 5)
    assert _codecs.utf_8_decode(bytearray(b"caf\xc3\xa9")) == ("caf\xe9", 5)
    # Stateful incomplete multi-byte sequence
    assert _codecs.utf_8_decode(b"ab\xe2\x82", "strict", False) == ("ab", 2)
    assert_raises(
        UnicodeDecodeError, _codecs.utf_8_decode, b"ab\xe2\x82", "strict", True
    )
    # Truncated surrogate is held back when final=False
    assert _codecs.utf_8_decode(b"\xed\xa0", "strict", False) == ("", 0)
    assert_raises(
        UnicodeDecodeError, _codecs.utf_8_decode, b"\xed\xa0", "strict", True
    )
    assert _codecs.utf_8_decode(
        b"\xed\xa0\x80", "surrogatepass", True
    ) == ("\ud800", 3)
    assert _codecs.utf_8_decode(
        b"a\xffb", "replace", True
    ) == ("a\ufffdb", 3)
    assert _codecs.utf_8_decode(b"a\xffb", "ignore", True) == ("ab", 3)
    assert _codecs.utf_8_decode(
        b"a\xffb", "backslashreplace", True
    ) == ("a\\xffb", 3)
    assert _codecs.utf_8_decode(
        b"a\xffb", "surrogateescape", True
    ) == ("a\udcffb", 3)


def test_ascii_latin1():
    assert _codecs.ascii_encode("abc") == (b"abc", 3)
    assert _codecs.ascii_encode("a\xe9b", "ignore") == (b"ab", 3)
    assert _codecs.ascii_encode("a\xe9b", "replace") == (b"a?b", 3)
    assert _codecs.ascii_encode("a\xe9b", "xmlcharrefreplace") == (
        b"a&#233;b", 3
    )
    assert _codecs.ascii_encode("a\xe9b", "backslashreplace") == (
        b"a\\xe9b", 3
    )
    assert_raises(UnicodeEncodeError, _codecs.ascii_encode, "\xe9")

    assert _codecs.ascii_decode(b"abc") == ("abc", 3)
    assert _codecs.ascii_decode(b"a\xffb", "ignore") == ("ab", 3)
    assert _codecs.ascii_decode(b"a\xffb", "replace") == ("a\ufffdb", 3)
    assert_raises(UnicodeDecodeError, _codecs.ascii_decode, b"\x80")

    assert _codecs.latin_1_encode("a\xff") == (b"a\xff", 2)
    assert _codecs.latin_1_encode("a\u0100", "replace") == (b"a?", 2)
    assert_raises(UnicodeEncodeError, _codecs.latin_1_encode, "\u0100")
    assert _codecs.latin_1_decode(b"a\xff") == ("a\xff", 2)


def test_utf16():
    assert _codecs.utf_16_encode("A") == (b"\xff\xfeA\x00", 1)
    assert _codecs.utf_16_encode("A", None, -1) == (b"A\x00", 1)
    assert _codecs.utf_16_encode("A", None, 1) == (b"\x00A", 1)
    assert _codecs.utf_16_encode("A", None, 2) == (b"\x00A", 1)
    assert _codecs.utf_16_le_encode("A\U0001f600") == (
        b"A\x00=\xd8\x00\xde", 2
    )
    assert _codecs.utf_16_be_encode("A\U0001f600") == (
        b"\x00A\xd8=\xde\x00", 2
    )

    assert _codecs.utf_16_decode(b"\xff\xfeA\x00") == ("A", 4)
    assert _codecs.utf_16_decode(b"\xfe\xff\x00A") == ("A", 4)
    assert _codecs.utf_16_le_decode(b"A\x00") == ("A", 2)
    assert _codecs.utf_16_be_decode(b"\x00A") == ("A", 2)

    # Stateful utf_16_ex_decode
    assert _codecs.utf_16_ex_decode(b"", "strict", 0, False) == ("", 0, 0)
    assert _codecs.utf_16_ex_decode(b"\xff", "strict", 0, False) == ("", 0, 0)
    assert _codecs.utf_16_ex_decode(b"\xff\xfe", "strict", 0, False) == (
        "", 2, -1
    )
    assert _codecs.utf_16_ex_decode(b"\xfe\xff\x00A", "strict", 0, False) == (
        "A", 4, 1
    )
    assert _codecs.utf_16_ex_decode(b"A\x00", "strict", 0, False) == (
        "A", 2, 0
    )
    assert _codecs.utf_16_ex_decode(
        b"\xff\xfeA\x00", "strict", -1, False
    ) == ("\ufeffA", 4, -1)
    assert _codecs.utf_16_ex_decode(
        b"\xfe\xff\x00A", "strict", 1, False
    ) == ("\ufeffA", 4, 1)
    # Trailing odd byte and trailing high surrogate held back when final=False
    assert _codecs.utf_16_le_decode(b"A\x00B", "strict", False) == ("A", 2)
    assert_raises(
        UnicodeDecodeError, _codecs.utf_16_le_decode, b"A\x00B", "strict", True
    )
    assert _codecs.utf_16_le_decode(b"A\x00=\xd8", "strict", False) == ("A", 2)
    assert_raises(
        UnicodeDecodeError,
        _codecs.utf_16_le_decode,
        b"A\x00=\xd8",
        "strict",
        True,
    )


def test_utf32():
    assert _codecs.utf_32_encode("A") == (
        b"\xff\xfe\x00\x00A\x00\x00\x00", 1
    )
    assert _codecs.utf_32_encode("A", None, -1) == (b"A\x00\x00\x00", 1)
    assert _codecs.utf_32_encode("A", None, 1) == (b"\x00\x00\x00A", 1)
    assert _codecs.utf_32_le_encode("A") == (b"A\x00\x00\x00", 1)
    assert _codecs.utf_32_be_encode("A") == (b"\x00\x00\x00A", 1)

    assert _codecs.utf_32_decode(b"\xff\xfe\x00\x00A\x00\x00\x00") == ("A", 8)
    assert _codecs.utf_32_decode(b"\x00\x00\xfe\xff\x00\x00\x00A") == ("A", 8)
    assert _codecs.utf_32_le_decode(b"A\x00\x00\x00B\x00", "strict", False) == (
        "A", 4
    )
    assert_raises(
        UnicodeDecodeError,
        _codecs.utf_32_le_decode,
        b"A\x00\x00\x00B\x00",
        "strict",
        True,
    )
    assert _codecs.utf_32_be_decode(b"\x00\x00\x00A") == ("A", 4)

    assert _codecs.utf_32_ex_decode(b"", "strict", 0, False) == ("", 0, 0)
    assert _codecs.utf_32_ex_decode(b"\xff\xfe", "strict", 0, False) == (
        "", 0, 0
    )
    assert _codecs.utf_32_ex_decode(
        b"\xff\xfe\x00\x00", "strict", 0, False
    ) == ("", 4, -1)
    assert _codecs.utf_32_ex_decode(
        b"\x00\x00\xfe\xff\x00\x00\x00A", "strict", 0, False
    ) == ("A", 8, 1)


def test_utf7():
    enc, n = _codecs.utf_7_encode("abc+def\xe4")
    assert n == 8
    assert _codecs.utf_7_decode(enc, "strict", True) == ("abc+def\xe4", len(enc))
    assert _codecs.utf_7_decode(b"abc+AOQ", "strict", False) == ("abc", 3)
    assert _codecs.utf_7_decode(b"abc+AOQ-", "strict", False) == ("abc\xe4", 8)
    assert _codecs.utf_7_decode(b"abc+", "strict", False) == ("abc", 3)
    assert _codecs.utf_7_decode(b"abc+", "strict", True) == ("abc", 4)
    assert_raises(
        UnicodeDecodeError, _codecs.utf_7_decode, b"+AO", "strict", True
    )


def test_escapes_and_readbuffer():
    assert _codecs.unicode_escape_encode("a\n\t\\\xe9\u20ac") == (
        b"a\\n\\t\\\\\\xe9\\u20ac", 6
    )
    assert _codecs.unicode_escape_decode(b"a\\n\\x41\\u0042") == ("a\nAB", 13)
    assert _codecs.unicode_escape_decode("a\\n\\x41") == ("a\nA", 7)
    assert _codecs.unicode_escape_decode(b"abc\\u12", "strict", False) == (
        "abc", 3
    )
    assert_raises(
        UnicodeDecodeError,
        _codecs.unicode_escape_decode,
        b"abc\\u12",
        "strict",
        True,
    )
    assert_raises(
        UnicodeDecodeError,
        _codecs.unicode_escape_decode,
        b"abc\\xz",
        "strict",
        False,
    )
    assert _codecs.unicode_escape_decode(b"abc\\", "strict", False) == (
        "abc", 3
    )
    assert_raises(
        UnicodeDecodeError,
        _codecs.unicode_escape_decode,
        b"abc\\",
        "strict",
        True,
    )

    assert _codecs.raw_unicode_escape_encode("a\xe9\u20ac") == (
        b"a\xe9\\u20ac", 3
    )
    assert _codecs.raw_unicode_escape_decode(b"a\\u0041") == ("aA", 7)
    assert _codecs.raw_unicode_escape_decode("a\\u0041") == ("aA", 7)
    assert _codecs.raw_unicode_escape_decode(b"abc\\", "strict", False) == (
        "abc", 3
    )
    assert _codecs.raw_unicode_escape_decode(b"abc\\", "strict", True) == (
        "abc\\", 4
    )
    assert _codecs.raw_unicode_escape_decode(b"abc\\u12", "strict", False) == (
        "abc", 3
    )
    assert_raises(
        UnicodeDecodeError,
        _codecs.raw_unicode_escape_decode,
        b"abc\\u12zz",
        "strict",
        False,
    )

    assert _codecs.escape_encode(b"a\x00\n\r\t\x7f\x80'\\\"") == (
        b"a\\x00\\n\\r\\t\\x7f\\x80\\'\\\\\"", 10
    )
    assert_raises(TypeError, _codecs.escape_encode, bytearray(b"abc"))
    assert _codecs.escape_decode(b"a\\x41\\n\\012") == (b"aA\n\n", 11)
    assert _codecs.escape_decode("a\\x41\\n") == (b"aA\n", 7)
    assert _codecs.escape_decode(bytearray(b"a\\nb")) == (b"a\nb", 4)
    assert _codecs.escape_decode(b"\\xz", "replace") == (b"?z", 3)
    assert _codecs.escape_decode(b"\\xz", "ignore") == (b"z", 3)
    assert _codecs.escape_decode(b"\\x4z", "replace") == (b"?z", 4)
    assert _codecs.escape_decode(b"\\x4z", "ignore") == (b"z", 4)
    assert _codecs.escape_decode(b"\\400") == (b"\x00", 4)
    assert_raises(ValueError, _codecs.escape_decode, b"abc\\")
    assert_raises(ValueError, _codecs.escape_decode, b"\\xz")
    assert_raises(ValueError, _codecs.escape_decode, b"\\xz", "bogus")

    assert _codecs.readbuffer_encode(b"hello") == (b"hello", 5)
    assert _codecs.readbuffer_encode(bytearray(b"hi")) == (b"hi", 2)
    assert _codecs.readbuffer_encode("caf\xe9") == (b"caf\xc3\xa9", 5)


def test_charmap():
    assert _codecs.charmap_decode(b"abc") == ("abc", 3)
    assert _codecs.charmap_encode("abc") == (b"abc", 3)

    tbl = "\x00a\ufffeb"
    enc_map = _codecs.charmap_build(tbl)
    assert _codecs.charmap_decode(b"\x00\x01\x03", "strict", tbl) == (
        "\x00ab", 3
    )
    assert _codecs.charmap_encode("\x00ab", "strict", enc_map) == (
        b"\x00\x01\x03", 3
    )
    assert_raises(
        UnicodeEncodeError, _codecs.charmap_encode, "\ufffe", "strict", enc_map
    )
    assert_raises(
        UnicodeDecodeError, _codecs.charmap_decode, b"\x02", "strict", tbl
    )

    # Non-NUL-at-0 table includes all indices
    enc_map2 = _codecs.charmap_build("a\ufffeb")
    assert _codecs.charmap_encode("\ufffe", "strict", enc_map2) == (b"\x01", 1)
    assert_raises(TypeError, _codecs.charmap_build, "")
    assert_raises(TypeError, _codecs.charmap_build, 123)

    # Custom mapping object for charmap_encode / charmap_decode
    class CustomMap:
        def __getitem__(self, k):
            if k == 65:
                return b"XX"
            if k == 1:
                return "ZZ"
            raise KeyError(k)

    assert _codecs.charmap_encode("A", "strict", CustomMap()) == (b"XX", 1)
    assert _codecs.charmap_decode(b"\x01", "strict", CustomMap()) == ("ZZ", 1)


def test_registry_and_encodings():
    # Built-in encodings via codecs.lookup / encode / decode
    info = codecs.lookup("UTF-8")
    assert info.name == "utf-8"
    assert codecs.lookup("utf_8") is info

    assert codecs.encode("hello \u20ac", "utf-8") == b"hello \xe2\x82\xac"
    assert codecs.decode(b"hello \xe2\x82\xac", "utf-8") == "hello \u20ac"
    assert codecs.encode("hello", encoding="ascii", errors="strict") == b"hello"
    assert codecs.decode(b"hello", encoding="ascii", errors="strict") == "hello"

    # Charmap encoding from stdlib/encodings (cp1252)
    assert codecs.encode("hello \u20ac", "cp1252") == b"hello \x80"
    assert codecs.decode(b"hello \x80", "cp1252") == "hello \u20ac"
    assert "hello \u20ac".encode("cp1252") == b"hello \x80"
    assert b"hello \x80".decode("cp1252") == "hello \u20ac"
    assert_raises(UnicodeEncodeError, codecs.encode, "\ufffe", "cp1252")

    # Non-text codec (rot_13) via codecs.encode / codecs.decode
    assert codecs.encode("hello", "rot-13") == "uryyb"
    assert codecs.decode("uryyb", "rot-13") == "hello"
    assert_raises(LookupError, "hello".encode, "rot-13")

    # Argument validation
    assert_raises(TypeError, _codecs.lookup, 123)
    assert_raises(ValueError, _codecs.lookup, "a\x00b")
    assert_raises(UnicodeEncodeError, _codecs.lookup, "\ud800")
    assert_raises(TypeError, _codecs.encode, "a", errors=None)
    assert_raises(TypeError, _codecs.encode, "a", encoding=None)
    assert_raises(TypeError, _codecs.register, 123)

    # Custom codec registration & unregistration
    seen = []

    def my_encode(s, errors="strict"):
        return (s.upper().encode("ascii", errors), len(s))

    def my_decode(b, errors="strict"):
        return (bytes(b).decode("ascii", errors).lower(), len(b))

    def my_search(name):
        seen.append(name)
        if name == "my_custom_codec":
            return codecs.CodecInfo(
                name="my-custom-codec",
                encode=my_encode,
                decode=my_decode,
            )
        if name == "my_nontext":
            return codecs.CodecInfo(
                name="my-nontext",
                encode=lambda x, e="strict": (x + "!", len(x)),
                decode=lambda x, e="strict": (x[:-1], len(x)),
                _is_text_encoding=False,
            )
        if name == "my_bad_tuple":
            return (my_encode, my_decode)
        if name == "my_raw4":
            return (my_encode, my_decode, None, None)
        if name == "my_bad_ret":
            return (lambda x, e="strict": "not2",
                    lambda x, e="strict": "not2", None, None)
        if name == "my_any":
            return codecs.CodecInfo(
                name="my-any",
                encode=lambda x, e="strict": (x * 2, 1),
                decode=lambda x, e="strict": (x // 2, 1),
                _is_text_encoding=False,
            )
        if name == "my_boom":
            def boom(x, e="strict"):
                raise ValueError("boom!")
            return (boom, boom, None, None)
        return None

    codecs.register(my_search)
    try:
        ci = codecs.lookup("My-Custom Codec")
        assert ci.name == "my-custom-codec"
        assert seen == ["my_custom_codec"]
        # Cached on second lookup
        assert codecs.lookup("MY_CUSTOM_CODEC") is ci
        assert len(seen) == 1

        assert codecs.encode("Abc", "my-custom-codec") == b"ABC"
        assert codecs.decode(b"ABC", "my-custom-codec") == "abc"
        assert "Abc".encode("my-custom-codec") == b"ABC"
        assert b"ABC".decode("my-custom-codec") == "abc"

        # Plain 4-tuple codec
        assert codecs.encode("hi", "my-raw4") == b"HI"
        assert "hi".encode("my-raw4") == b"HI"
        assert b"HI".decode("my-raw4") == "hi"

        # Arbitrary object codec via codecs.encode/decode
        assert codecs.encode(21, "my-any") == 42
        assert codecs.decode(42, "my-any") == 21

        # Non-2-tuple return from encoder/decoder
        assert_raises(TypeError, codecs.encode, "a", "my-bad-ret")
        assert_raises(TypeError, codecs.decode, b"a", "my-bad-ret")

        # Exception note added by registry encode/decode
        err_e = assert_raises(ValueError, codecs.encode, "a", "my-boom")
        assert any("encoding with 'my-boom' codec failed" in n
                   for n in getattr(err_e, "__notes__", []))
        err_d = assert_raises(ValueError, codecs.decode, b"a", "my-boom")
        assert any("decoding with 'my-boom' codec failed" in n
                   for n in getattr(err_d, "__notes__", []))

        # Non-text custom codec
        assert codecs.encode("hi", "my-nontext") == "hi!"
        assert codecs.decode("hi!", "my-nontext") == "hi"
        assert_raises(LookupError, "hi".encode, "my-nontext")

        # Invalid return from search function
        assert_raises(TypeError, codecs.lookup, "my-bad-tuple")
    finally:
        codecs.unregister(my_search)

    # Unregister cleared the cache and removed the search function
    assert_raises(LookupError, codecs.lookup, "my-custom-codec")
    # Unregistering again is a no-op
    codecs.unregister(my_search)


def test_error_handlers():
    assert codecs.strict_errors is not None
    assert codecs.ignore_errors is not None
    assert codecs.replace_errors is not None
    assert codecs.xmlcharrefreplace_errors is not None
    assert codecs.backslashreplace_errors is not None
    assert codecs.namereplace_errors is not None

    e_enc = UnicodeEncodeError("ascii", "a\xe9b", 1, 2, "bad")
    e_dec = UnicodeDecodeError("utf-8", b"a\xffb", 1, 2, "bad")
    e_trn = UnicodeTranslateError("a\xe9b", 1, 2, "bad")

    assert_raises(UnicodeEncodeError, codecs.strict_errors, e_enc)
    assert_raises(TypeError, codecs.strict_errors, 42)
    assert codecs.ignore_errors(e_enc) == ("", 2)
    assert codecs.ignore_errors(e_dec) == ("", 2)
    assert codecs.ignore_errors(e_trn) == ("", 2)
    assert_raises(TypeError, codecs.ignore_errors, ValueError("x"))

    assert codecs.replace_errors(e_enc) == ("?", 2)
    assert codecs.replace_errors(e_dec) == ("\ufffd", 2)
    assert codecs.replace_errors(e_trn) == ("\ufffd", 2)
    assert codecs.xmlcharrefreplace_errors(e_enc) == ("&#233;", 2)
    assert_raises(TypeError, codecs.xmlcharrefreplace_errors, e_dec)
    assert codecs.backslashreplace_errors(e_enc) == ("\\xe9", 2)
    assert codecs.backslashreplace_errors(e_dec) == ("\\xff", 2)
    assert codecs.backslashreplace_errors(e_trn) == ("\\xe9", 2)

    se = codecs.lookup_error("surrogateescape")
    e_se_enc = UnicodeEncodeError("ascii", "\udc80", 0, 1, "bad")
    assert se(e_se_enc) == (b"\x80", 1)
    assert se(e_dec) == ("\udcff", 2)

    sp = codecs.lookup_error("surrogatepass")
    e_sp_enc = UnicodeEncodeError("utf-8", "\ud800", 0, 1, "bad")
    assert sp(e_sp_enc) == (b"\xed\xa0\x80", 1)
    e_sp_dec = UnicodeDecodeError("utf-8", b"\xed\xa0\x80", 0, 1, "bad")
    assert sp(e_sp_dec) == ("\ud800", 3)

    assert_raises(LookupError, codecs.lookup_error, "no_such_handler_xyz")
    assert_raises(TypeError, codecs.register_error, "bad", 123)

    # Custom error handlers
    codecs.register_error("my_dec_rep", lambda e: ("[BAD]", e.end))
    assert b"a\xffb".decode("utf-8", "my_dec_rep") == "a[BAD]b"
    assert _codecs.utf_8_decode(b"a\xffb", "my_dec_rep", True) == (
        "a[BAD]b", 3
    )

    codecs.register_error("my_neg", lambda e: ("?", -1))
    assert b"a\xffb".decode("utf-8", "my_neg") == "a?b"
    assert "a\xe9b".encode("ascii", "my_neg") == b"a?b"

    codecs.register_error("my_oob", lambda e: ("?", 99))
    assert_raises(IndexError, b"a\xffb".decode, "utf-8", "my_oob")
    assert_raises(IndexError, "a\xe9b".encode, "ascii", "my_oob")

    codecs.register_error("my_enc_bytes", lambda e: (b"<E>", e.end))
    assert "a\xe9b".encode("ascii", "my_enc_bytes") == b"a<E>b"
    assert _codecs.ascii_encode("a\xe9b", "my_enc_bytes") == (b"a<E>b", 3)

    def swap_handler(e):
        e.object = b"XYZ"
        return ("!", 1)

    codecs.register_error("my_swap", swap_handler)
    assert b"a\xffb".decode("utf-8", "my_swap") == "a!YZ"

    codecs.register_error("my_bad_ret", lambda e: "not-a-tuple")
    assert_raises(TypeError, b"a\xffb".decode, "utf-8", "my_bad_ret")
    assert_raises(TypeError, "a\xe9b".encode, "ascii", "my_bad_ret")


def test_incremental_codecs():
    text = "Hello, \xe9 \u20ac \U0001f600!"
    for enc in ("utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be",
                "utf-32", "utf-32-le", "utf-32-be", "utf-7"):
        inc_enc = codecs.getincrementalencoder(enc)()
        inc_dec = codecs.getincrementaldecoder(enc)()
        encoded_parts = [inc_enc.encode(ch) for ch in text]
        encoded_parts.append(inc_enc.encode("", final=True))
        raw = b"".join(encoded_parts)
        if enc != "utf-7":
            assert raw == codecs.encode(text, enc), f"inc encode mismatch: {enc}"
        else:
            assert codecs.decode(raw, enc) == text

        decoded_parts = [inc_dec.decode(bytes([b])) for b in raw]
        decoded_parts.append(inc_dec.decode(b"", final=True))
        out = "".join(decoded_parts)
        assert out == text, f"inc decode mismatch for {enc}: {out!r}"

    # iterencode / iterdecode
    chunks = list(codecs.iterencode(["Hello ", "\u20ac ", "\U0001f600"], "utf-8"))
    raw = b"".join(chunks)
    rebuilt = "".join(codecs.iterdecode([raw[:5], raw[5:9], raw[9:]], "utf-8"))
    assert rebuilt == "Hello \u20ac \U0001f600"

    # cp1252 incremental
    cp_enc = codecs.getincrementalencoder("cp1252")()
    cp_dec = codecs.getincrementaldecoder("cp1252")()
    b = cp_enc.encode("Price: \u20ac10", final=True)
    assert b == b"Price: \x8010"
    assert cp_dec.decode(b, final=True) == "Price: \u20ac10"

    # UTF-16 incremental getstate / setstate / reset
    d1 = codecs.getincrementaldecoder("utf-16")()
    raw16 = codecs.encode("AB", "utf-16")
    assert d1.decode(raw16[:1]) == ""
    st = d1.getstate()
    d2 = codecs.getincrementaldecoder("utf-16")()
    d2.setstate(st)
    assert d2.decode(raw16[1:], final=True) == "AB"
    d2.reset()
    assert d2.decode(raw16, final=True) == "AB"


if __name__ == "__main__":
    test_exports()
    test_utf8()
    test_ascii_latin1()
    test_utf16()
    test_utf32()
    test_utf7()
    test_escapes_and_readbuffer()
    test_charmap()
    test_registry_and_encodings()
    test_error_handlers()
    test_incremental_codecs()
    print("OK: all _codecs tests passed")
