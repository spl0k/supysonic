# This file is part of Supysonic.
# Supysonic is a Python implementation of the Subsonic server API.
#
# Copyright (C) 2013-2026 Alban 'spl0k' Féron
#
# Distributed under terms of the GNU AGPLv3 license.

from flask import request

from ..app.flask import app_layer
from ..db.models import User
from ._blueprint import api_routing
from ._exceptions import Forbidden
from ._helpers import admin_only, decode_password, get_bool, get_mail


@api_routing("/getUser")
def user_info():
    username = request.values["username"]

    if username != request.user.name and not request.user.admin:
        raise Forbidden()

    user = User.get(name=username)
    return request.formatter("user", user.as_subsonic_user(app_layer.scrobblers))


@api_routing("/getUsers")
@admin_only
def users_info():
    scrobblers = app_layer.scrobblers
    return request.formatter(
        "users", {"user": [u.as_subsonic_user(scrobblers) for u in User.select()]}
    )


def get_roles_dict():
    return {role: get_bool(role + "Role", False) for role in ("admin", "jukebox")}


@api_routing("/createUser")
@admin_only
def user_add():
    source = app_layer.config.auth.api_create_source
    if not source:
        raise Forbidden("User creation through the API is disabled")

    username = request.values["username"]
    password = request.values["password"]
    email = get_mail("email")
    roles = get_roles_dict()

    password = decode_password(password)

    app_layer.users.add(
        username,
        password,
        source=source,
        mail=email,
        **roles,
    )

    return request.formatter.empty


@api_routing("/deleteUser")
@admin_only
def user_del():
    username = request.values["username"]
    app_layer.users.delete_by_name(username)

    return request.formatter.empty


@api_routing("/changePassword")
def user_changepass():
    username = request.values["username"]
    password = request.values["password"]

    if username != request.user.name and not request.user.admin:
        raise Forbidden()

    password = decode_password(password)
    app_layer.users.change_password2(username, password)

    return request.formatter.empty


@api_routing("/updateUser")
@admin_only
def user_edit():
    username = request.values["username"]
    user = User.get(name=username)
    users = app_layer.users

    # Parse and check everything before changing anything
    if "password" in request.values and not users.can_change_password(user):
        raise Forbidden(f"The password of '{username}' can't be changed")
    if "email" in request.values and not users.can_change_mail(user):
        raise Forbidden(f"The email address of '{username}' can't be changed")
    password = request.values.get("password")
    if password is not None:
        password = decode_password(password)
    mail = get_mail("email") if "email" in request.values else None
    admin = get_bool("adminRole")
    jukebox = get_bool("jukeboxRole")

    if password is not None:
        users.change_password2(user, password)
    if "email" in request.values:
        users.set_mail(user, mail)
    if admin is not None:
        user.admin = admin
    if jukebox is not None:
        user.jukebox = jukebox

    user.save()

    return request.formatter.empty
