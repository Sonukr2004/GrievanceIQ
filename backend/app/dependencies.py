from typing import Annotated

from fastapi import Depends, Request

from .db import serialize
from .security import actor

User = Annotated[dict, Depends(actor)]


def db_for(request: Request):
    return request.app.state.db


DB = Annotated[object, Depends(db_for)]


def profile(user):
    return serialize({k: v for k, v in user.items() if k != "password_hash"})


def page(collection, filt, limit=50, offset=0, projection=None):
    rows = collection.find(filt, projection).sort("_id", -1).skip(offset).limit(limit)
    return {"items": serialize(list(rows)), "total": collection.count_documents(filt)}
