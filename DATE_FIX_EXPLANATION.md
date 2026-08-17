# Donor Registration Date Fix - Explanation

## Problem
The donor registration endpoint was throwing a 500 error with the message:
```
str object has no attribute toordinal
```

## Root Cause Analysis

### Registration Flow
1. **API Endpoint** (`app/api/v1/auth.py:30-42`)
   - Receives `UserRegistrationRequest` with `profile: dict`
   - The `profile` field is a plain `dict` type (not validated against DonorBase schema)
   - Passes `profile_data=request.profile` to auth_service

2. **Auth Service** (`app/services/auth_service.py:130-153`)
   - Extracts `dob = profile_data.get("date_of_birth")` at line 134
   - **Problem**: Since `profile` is a plain dict, the value remains as the string `"1990-04-12"`
   - Passes this string directly to `Donor()` constructor at line 147

3. **SQLAlchemy Model** (`app/models/donors.py:25`)
   - Defines `date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)`
   - Expects a Python `datetime.date` object
   - When it receives a string, SQLAlchemy/psycopg2 tries to call `.toordinal()` (a date method) on the string
   - **Result**: `str object has no attribute toordinal` → 500 error

### Why DonorBase Schema Didn't Help
The `DonorBase` schema correctly defines `date_of_birth: datetime.date`, but it's never used during registration because:
- `UserRegistrationRequest.profile` is typed as `dict`
- Pydantic doesn't validate dict fields against nested schemas
- The string passes through unchanged

## The Fix

### Changes Made

**File: `app/services/auth_service.py`**

1. **Added import** (line 2):
   ```python
   from datetime import date, datetime, timezone
   ```
   (Added `date` to the existing imports)

2. **Added date conversion** (lines 141-143):
   ```python
   # Convert date_of_birth from string to datetime.date if needed
   if isinstance(dob, str):
       dob = date.fromisoformat(dob)
   ```
   
   This converts the ISO format date string (e.g., `"1990-04-12"`) to a Python `datetime.date` object before passing it to the Donor model.

### Why This Fix Works

- **Minimal**: Only 3 lines of code added
- **Safe**: Checks `isinstance(dob, str)` before converting, so it won't break if a date object is already passed
- **Correct**: Uses `date.fromisoformat()` which properly parses ISO 8601 date strings (YYYY-MM-DD format)
- **Non-breaking**: Doesn't change the API payload or DonorBase schema as requested

## Before vs After

### Before (Broken)
```python
dob = profile_data.get("date_of_birth")  # Returns "1990-04-12" (string)
donor = Donor(date_of_birth=dob, ...)     # Passes string to SQLAlchemy
# Result: str object has no attribute toordinal ❌
```

### After (Fixed)
```python
dob = profile_data.get("date_of_birth")  # Returns "1990-04-12" (string)
if isinstance(dob, str):
    dob = date.fromisoformat(dob)         # Converts to datetime.date(1990, 4, 12)
donor = Donor(date_of_birth=dob, ...)     # Passes date object to SQLAlchemy
# Result: Success ✅
```

## Test Verification

Created `test_date_fix.py` to verify the conversion logic:
```python
✓ '1990-04-12' → 1990-04-12 (type: date)
✓ '2000-01-01' → 2000-01-01 (type: date)
✓ '1985-12-31' → 1985-12-31 (type: date)
```

All tests passed! The fix correctly converts string dates to date objects.

## Impact

- ✅ Fixes the 500 error during donor registration
- ✅ No changes to API payload required
- ✅ No changes to DonorBase schema required
- ✅ Backward compatible (works with both string and date inputs)
- ✅ Minimal code change (3 lines added)
