"""HTTP endpoints for the shared outfit and scene library."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse

from .library import Library
from .library_models import (ImageOptions, ItemId, ItemPatch, Kind, LibraryItem, Mode, OutfitCreate, ReferenceBoxes,
                             RejectRequest, RoomRequestText, Status, StyleSelection, WriteRequest)

router = APIRouter(prefix='/api/library')


def _library(request: Request) -> Library:
    return request.app.state.library


Store = Annotated[Library, Depends(_library)]


@router.get('', response_model=list[LibraryItem])
def list_items(library: Store, kind: Kind | None = None, status: Status | None = None):
    return library.list(kind, status)


@router.get('/image-options', response_model=ImageOptions)
def image_options(library: Store):
    return library.image_options()


@router.post('/outfits', response_model=LibraryItem, status_code=201)
def create_outfit(body: OutfitCreate, library: Store):
    return library.create_outfit(body.style_ids, body.request, body.source_brief_id)


@router.post('/rooms', response_model=LibraryItem, status_code=201)
def create_room(library: Store, style_id: Annotated[str, Form()],
                mode: Annotated[Mode, Form()], reference: Annotated[UploadFile, File()],
                request: Annotated[RoomRequestText, Form()] = '',
                source_brief_id: Annotated[str | None, Form()] = None,
                base_room: Annotated[str | None, Form()] = None,
                base_area: Annotated[int | None, Form()] = None):
    """base_room, base_area (V7.279): an angle of an existing room, for one of its word-only areas or a new one."""
    return library.create_room(style_id, request, mode, reference.file, source_brief_id, base_room, base_area)


@router.get('/{item_id}', response_model=LibraryItem)
def get_item(item_id: ItemId, library: Store):
    return library.get(item_id)


@router.post('/{item_id}/reference-boxes', response_model=LibraryItem)
def set_reference_boxes(item_id: ItemId, body: ReferenceBoxes, library: Store):
    return library.reference_boxes(item_id, body.boxes)


@router.post('/{item_id}/write', response_model=LibraryItem)
def write_item(item_id: ItemId, library: Store, body: WriteRequest | None = None):
    return library.write(item_id, body.feedback if body else None)


@router.patch('/{item_id}', response_model=LibraryItem)
def patch_item(item_id: ItemId, body: ItemPatch, library: Store):
    return library.patch(item_id, body)


@router.post('/{item_id}/image', response_model=LibraryItem, status_code=202)
def generate_image(item_id: ItemId, library: Store, background: BackgroundTasks):
    return library.queue_image(item_id, background)


@router.post('/{item_id}/area', response_model=LibraryItem)
def write_area(item_id: ItemId, library: Store):
    return library.area(item_id)


@router.post('/{item_id}/approve', response_model=LibraryItem)
def approve_item(item_id: ItemId, body: StyleSelection, library: Store):
    return library.approve(item_id, body.style_ids)


@router.post('/{item_id}/reject', response_model=LibraryItem)
def reject_item(item_id: ItemId, body: RejectRequest, library: Store):
    return library.reject(item_id, body.reason)


@router.post('/{item_id}/reopen', response_model=LibraryItem)
def reopen_item(item_id: ItemId, library: Store):
    return library.reopen(item_id)


@router.get('/{item_id}/image')
def get_image(item_id: ItemId, library: Store):
    return FileResponse(library.file(item_id, 'image'), media_type='image/jpeg')


@router.get('/{item_id}/reference')
def get_reference(item_id: ItemId, library: Store):
    return FileResponse(library.file(item_id, 'reference'), media_type='image/jpeg', headers={'Cache-Control': 'private'})
