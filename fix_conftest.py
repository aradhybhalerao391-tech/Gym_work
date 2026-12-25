with open('backend/tests/conftest.py', 'r') as f:
    content = f.read()

old = """@pytest.fixture(autouse=True)
def fixed_otp(monkeypatch):
    from app.security import new_otp_code as _new_otp_code

    monkeypatch.setattr(_new_otp_code, "__call__", lambda: "135790")
    return "135790""""

new = """@pytest.fixture(autouse=True)
def fixed_otp(monkeypatch):
    from app.routers import auth as auth_router

    monkeypatch.setattr(auth_router, "new_otp_code", lambda: "135790")
    return "135790""""

if old in content:
    content = content.replace(old, new)
    with open('backend/tests/conftest.py', 'w') as f:
        f.write(content)
    print('Replaced successfully')
else:
    print('Pattern not found - showing surrounding context:')
    # Find the fixture
    idx = content.find('def fixed_otp')
    if idx >= 0:
        print(content[max(0,idx-100):idx+300])
    else:
        print('fixed_otp not found in file')
