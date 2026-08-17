import uuid
from datetime import date, datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core import security
from app.core.exceptions import (
    CreditialsException,
    PermissionDeniedException,
    RecordAlreadyExistsException,
    RecordNotFoundException,
)
from app.models.donors import Donor
from app.models.organizations import BloodBank, Hospital, Organization, OrganizationType
from app.models.users import User, UserRole
from app.schemas.users import UserCreate


async def verify_user_credentials(
    db: AsyncSession, email: str, password: str
) -> User:
    """Verify standard email/password authentication. Update last login on success."""
    result = await db.execute(select(User).filter(User.email == email))
    user = result.scalars().first()

    if not user or not security.verify_password(password, user.hashed_password):
        raise CreditialsException("Invalid email or password")

    if not user.is_active:
        raise PermissionDeniedException("User account is deactivated")

    # Update login timestamp
    user.last_login_at = datetime.now(timezone.utc)
    db.add(user)
    await db.commit()
    return user


async def register_new_user(
    db: AsyncSession,
    email: str,
    password: str,
    role: UserRole,
    profile_data: dict,
) -> User:
    """Create a new user, checking email uniqueness, and initialize specialized profile (Donors or Organizations)."""
    # Verify unique email
    exists_result = await db.execute(select(User).filter(User.email == email))
    if exists_result.scalars().first():
        raise RecordAlreadyExistsException("A user with this email already exists")

    hashed_password = security.get_password_hash(password)

    # 1. Register User (create organization first if hospital/blood_bank)
    org_id = None
    if role in [UserRole.HOSPITAL, UserRole.BLOOD_BANK]:
        # Validate required business arguments
        org_name = profile_data.get("name")
        address = profile_data.get("address")
        phone = profile_data.get("phone")
        license_number = profile_data.get("license_number")

        if not all([org_name, address, phone, license_number]):
            raise ValueError("Organization profile details and license are required")

        # Verify license number uniqueness
        if role == UserRole.HOSPITAL:
            license_check = await db.execute(
                select(Hospital).filter(Hospital.license_number == license_number)
            )
            if license_check.scalars().first():
                raise RecordAlreadyExistsException("Hospital license number is already registered")
        else:
            license_check = await db.execute(
                select(BloodBank).filter(BloodBank.license_number == license_number)
            )
            if license_check.scalars().first():
                raise RecordAlreadyExistsException("Blood bank license number is already registered")

        # Create Organization
        org_type = (
            OrganizationType.HOSPITAL
            if role == UserRole.HOSPITAL
            else OrganizationType.BLOOD_BANK
        )
        organization = Organization(
            name=org_name,
            organization_type=org_type,
            address=address,
            phone=phone,
            latitude=profile_data.get("latitude"),
            longitude=profile_data.get("longitude"),
            is_verified=False,  # Needs admin verification later
        )
        db.add(organization)
        await db.flush()  # Gets organization.id
        org_id = organization.id

        # Create specialized details
        if role == UserRole.HOSPITAL:
            hospital = Hospital(
                organization_id=org_id,
                license_number=license_number,
                beds_count=profile_data.get("beds_count"),
                has_icu=profile_data.get("has_icu", False),
                has_trauma=profile_data.get("has_trauma", False),
                surgical_volume_monthly=profile_data.get("surgical_volume_monthly"),
            )
            db.add(hospital)
        else:
            blood_bank = BloodBank(
                organization_id=org_id,
                license_number=license_number,
                storage_capacity_liters=profile_data.get("storage_capacity_liters"),
                operating_hours=profile_data.get("operating_hours"),
            )
            db.add(blood_bank)

    # 2. Save User
    user = User(
        email=email,
        hashed_password=hashed_password,
        role=role,
        is_active=True,
        # Check standard default confirmation
        is_verified=True if role == UserRole.ADMIN else False,
        organization_id=org_id,
    )
    db.add(user)
    await db.flush()

    # 3. Create Donor object if role == DONOR
    if role == UserRole.DONOR:
        full_name = profile_data.get("full_name")
        phone = profile_data.get("phone")
        dob = profile_data.get("date_of_birth")
        gender = profile_data.get("gender")
        blood_group_id_str = profile_data.get("blood_group_id")

        if not all([full_name, phone, dob, gender, blood_group_id_str]):
            raise ValueError("Donor full name, phone, birth date, gender and blood group are required")

        # Convert date_of_birth from string to datetime.date if needed
        if isinstance(dob, str):
            dob = date.fromisoformat(dob)

        blood_group_id = uuid.UUID(str(blood_group_id_str))

        donor = Donor(
            user_id=user.id,
            full_name=full_name,
            phone=phone,
            date_of_birth=dob,
            gender=gender,
            blood_group_id=blood_group_id,
            address=profile_data.get("address"),
            latitude=profile_data.get("latitude"),
            longitude=profile_data.get("longitude"),
            is_eligible=True,
        )
        db.add(donor)

    await db.commit()
    # Refresh to load relationships
    await db.refresh(user)
    return user
