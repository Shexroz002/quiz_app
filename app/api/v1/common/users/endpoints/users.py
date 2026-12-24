from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi_pagination import Page

from app.api.v1.common.auth.dependencies.current_user import get_current_user
from app.models.account.user import User
from app.schemas.account.users import UserListSchema, UserContactListSchema, UserDetailPatchSchema
from app.services.account.users import UserService, get_user_service

users_router = APIRouter(prefix="",)


@users_router.get("/{user_id}/", response_model=UserListSchema)
async def get_user(user_id: int, user_service: UserService = Depends(get_user_service)):
    user = await user_service.get(user_id)
    # Bellashuv bots have no profile to show, and a deleted account is gone.
    if not user or user.is_bot or user.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@users_router.put("/{user_id}/avatar/")
async def upload_avatar(
        user_id: int,
        avatar: UploadFile = File(...),
        user_service: UserService = Depends(get_user_service)
):
    return await user_service.upload_avatar(user_id, avatar)


@users_router.put("/{user_id}/", response_model=UserDetailPatchSchema)
async def update_user(
        user_id: int,
        user_update: UserDetailPatchSchema,
        user_service: UserService = Depends(get_user_service),
        current_user: User = Depends(get_current_user),
):
    return await user_service.update_user(user_id, current_user, user_update)


@users_router.get("/search", response_model=Page[UserContactListSchema])
async def search_users(
        search: str = None,
        user_service: UserService = Depends(get_user_service),
        current_user: User = Depends(get_current_user),
):
    return await user_service.search_users_for_contact(current_user_id=current_user.id, search=search)


@users_router.delete("/me/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_account(
        user_service: UserService = Depends(get_user_service),
        current_user: User = Depends(get_current_user),
):
    """Delete the signed-in person's own account.

    There is deliberately no ``user_id``: the only account a token can delete
    is the one it belongs to.

    The row is kept -- everything the person did points at it -- but the
    person is erased and hidden everywhere. See
    ``UserService.delete_account``. The access token stops working with this
    response, because `get_current_user` refuses a deleted account.
    """
    await user_service.delete_account(current_user)
