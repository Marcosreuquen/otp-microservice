from app.lib import jwt


def test_password_hash_round_trip():
    encoded = jwt.hash("correct horse battery staple")

    assert encoded.startswith("$2")
    assert jwt.verify("correct horse battery staple", encoded)
    assert not jwt.verify("wrong password", encoded)
