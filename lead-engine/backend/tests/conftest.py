import base64
import os
import tempfile

# Settings are read once; point them at a throwaway database before the app is imported.
_TMP = tempfile.mkdtemp(prefix="le-test-")
os.environ.update(
    LE_ENV="test",
    LE_DATA_DIR=_TMP,
    LE_DATABASE_URL=f"sqlite+aiosqlite:///{_TMP}/test.db".replace("\\", "/"),
    LE_SECRET_KEY="test-secret-key-0123456789-abcdefghijklmnop",
    LE_ENCRYPTION_KEY=base64.urlsafe_b64encode(b"0" * 32).decode(),
    LE_DEFAULT_ORG_SLUG="eduvas",
    LE_CORS_ORIGINS="[]",
    LE_SCHEDULER="false",
)

import httpx  # noqa: E402
import pyotp  # noqa: E402
import pytest  # noqa: E402

from app.core import ratelimit  # noqa: E402
from app.core.security import encrypt_secret, hash_password  # noqa: E402
from app.db.models import Base, Organization, User  # noqa: E402
from app.db.session import dispose_engine, get_engine, sessionmaker  # noqa: E402
from app.main import app  # noqa: E402

PASSWORD = "Passw0rd-123"
TOTP_SECRET = pyotp.random_base32()


@pytest.fixture(autouse=True)
async def fresh_db():
    ratelimit.reset()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await dispose_engine()


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def make_org(slug: str = "eduvas", name: str = "Eduvas", profile: str | None = "education") -> int:
    """A company. Tests are written for Eduvas (selling to schools), so the education profile is the default."""
    from app.services.profile import template

    async with sessionmaker()() as db:
        org = Organization(slug=slug, name=name, profile=template(profile) if profile else {},
                           industry="Education software" if profile == "education" else None)
        db.add(org)
        await db.commit()
        return org.id


async def make_user(
    org_id: int,
    email: str,
    role: str = "user",
    status: str = "active",
    *,
    owner: bool = False,
    totp: bool | None = None,
    must_change: bool = False,
    supervisor_id: int | None = None,
) -> int:
    if totp is None:
        totp = role == "admin"  # admins need 2FA; give them one by default
    async with sessionmaker()() as db:
        user = User(
            org_id=org_id,
            email=email,
            password_hash=hash_password(PASSWORD),
            full_name=email.split("@")[0].title(),
            role=role,
            status=status,
            is_org_owner=owner,
            is_platform_owner=owner,
            totp_enabled=totp,
            totp_secret_enc=encrypt_secret(TOTP_SECRET) if totp else None,
            must_change_password=must_change,
            supervisor_id=supervisor_id,
        )
        db.add(user)
        await db.commit()
        return user.id


async def login(client: httpx.AsyncClient, email: str, password: str = PASSWORD) -> dict:
    """Logs in (answering the 2FA step when asked) and returns auth headers."""
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    data = r.json()
    if data["mfa_required"]:
        r = await client.post(
            "/api/v1/auth/login/mfa", json={"mfa_token": data["mfa_token"], "code": pyotp.TOTP(TOTP_SECRET).now()}
        )
        assert r.status_code == 200, r.text
        data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}"}
