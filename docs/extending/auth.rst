Auth providers
==============

An *auth provider* is a source of user credentials: given a user name and a
password, it tells whether they're valid. Supysonic checks its own stored
passwords with the ``local`` provider, and other providers let users log in with
the credentials of an existing service instead, such as a directory or a mail
server.

Accounts and providers
----------------------

Whatever provider vouches for them, every user has an account in Supysonic's
database. That's what playlists, stars, ratings and client preferences are
attached to, and where the roles (admin, jukebox) are stored. A provider never
replaces the account: it only answers for credentials.

Each account remembers the provider owning it, by its
:attr:`~supysonic.auth.AuthProvider.name`, and authentication is routed
accordingly:

* For a name an account exists for, only the provider owning that account is
  asked. Another provider knowing a user of the same name, with another
  password, can't open it. If the owner isn't loaded anymore, the account can't
  log in.
* A name no account exists for is submitted to each provider in turn, in the
  order they're listed. The first one vouching for it gets an account created,
  owned by it, unless the :ref:`conf-auth` ``auto_provision`` option says
  otherwise.

``local`` only ever answers for the accounts it owns, so where it stands in the
list makes no difference. It can be left out altogether, which disables local
accounts.

Loading
-------

.. highlight:: ini

Providers are loaded from the ``auth`` option of the :ref:`conf-plugins`, a
space-separated list::

   [plugins]
   auth = local myplugins.fileauth

A bare name is one of the providers shipped with Supysonic. A name holding a dot
is the path of a Python module to import as-is, which must be importable from
every process using Supysonic's database: the web application, but also the
command-line interface and the daemon. Note that this means a top-level module
can't be used directly: put it in a package, so it has a dotted path.

The module must hold a ``PROVIDER`` attribute naming its ``AuthProvider``
subclass. Anything else — a module that can't be imported, one without that
attribute, or an attribute that isn't an ``AuthProvider`` subclass — aborts the
startup with an ``AuthProviderImportError`` naming the offending configuration
value. So do two loaded providers sharing the same name, or one without a name.

Each loaded provider is then built with the whole configuration, and asked
whether it's :attr:`~supysonic.auth.AuthProvider.configured`. One that says no
is dropped, as if it hadn't been listed at all, and a warning in the log says
so. The rest of the application may therefore assume that a loaded provider is
usable. Last, the tables of its :attr:`~supysonic.auth.AuthProvider.models` are
created if they're missing.

Checking credentials
--------------------

:meth:`~supysonic.auth.AuthProvider.authenticate` is the one method every
provider implements. The name and password it's given are whatever the user
typed, in a login form or in the settings of a Subsonic client. They're
untrusted input: a provider building a query out of them, such as an LDAP
filter, has to escape them. The password may be empty, which some services take
as an anonymous login rather than a failure: refuse it rather than let it
through.

Subsonic clients send the password along with every single request. The outcome
of a check is remembered for a while, as set by the ``cache_ttl`` and
``negative_cache_ttl`` options of the :ref:`conf-auth`, so a provider isn't
asked each time; it still shouldn't assume it's asked only once per session, nor
that it's asked at every request. It should answer quickly, and not hold any
state between calls that a concurrent call could trip on.

Changing accounts
-----------------

A provider may also allow some changes to the accounts it owns: setting their
password, email address or name, and creating new ones. Each kind of change is
a method of ``AuthProvider`` whose base implementation refuses it,
raising ``AuthProviderCapabilityError``: a provider supports a change by
overriding the matching method, and only then.

* :meth:`~supysonic.auth.AuthProvider.set_password`, for password changes made
  from the profile page, the ``changePassword`` and ``updateUser`` API calls or
  the ``user changepass`` command.
* :meth:`~supysonic.auth.AuthProvider.create_user`, for accounts created with a
  password. The :ref:`conf-auth` ``api_create_source`` option names the
  provider owning the accounts created through the API, which has to support
  it. An account can also be created without a password, ahead of its first
  login, for a user that already exists on the provider's side: the provider
  isn't involved then.
* :meth:`~supysonic.auth.AuthProvider.set_mail`, for email address changes, but
  only if the provider manages addresses (see below).
* :meth:`~supysonic.auth.AuthProvider.rename_user`, for renames (see below).

A provider failing to carry out a change it supports, such as a directory that
can't be reached, raises ``AuthProviderError``. Either way, the change is
refused, and so is any change to an account whose provider isn't loaded. The
web interface and the command-line interface show why; the API answers with
error 50 for an unsupported change, error 0 for a failure.

Managed fields
^^^^^^^^^^^^^^

A provider may also be the reference for some fields of the account, listing
them in :attr:`~supysonic.auth.AuthProvider.managed_fields`; only ``mail`` is
meaningful for now. Changing a managed field goes through the provider, and is
refused if it doesn't support it. A field the provider returns in the
:class:`~supysonic.auth.Identity` without listing it there is merely changed
locally, and overwritten at the next login.

Renames
^^^^^^^

For renames, overriding :meth:`~supysonic.auth.AuthProvider.rename_user` is what
matters, whatever the override does: it's how a provider says its accounts can
be renamed. Which override fits depends on how the provider recognizes its
users:

* By their name, such as a file of names and passwords, or a directory searched
  by user name: don't override it. Once renamed, the account would no longer
  match anyone on the provider's side, so renames are refused.
* By an identifier that stays the same when the user is renamed, such as the
  unique id a directory or an identity provider assigns to each user: override
  it doing nothing. The name doesn't matter to the provider, so renames are
  safe.
* By their name, in a directory Supysonic can write to: override it renaming
  the user there too.

The ``AuthProvider`` interface
------------------------------

.. autoclass:: supysonic.auth.AuthProvider
   :members:
   :special-members: __init__

.. autoclass:: supysonic.auth.Identity

Errors
------

.. automodule:: supysonic.auth.exceptions
   :members:
   :member-order: bysource

A simple example
----------------

Here's a provider reading users from a text file, one ``name:password`` per
line, in the spirit of an ``htpasswd`` file. The passwords are stored in clear
text, which keeps the example short but makes it unfit for anything else: a
real provider would store hashes. It lives in a package, so that it has a dotted
path to list in the configuration file::

   myplugins/
       __init__.py
       fileauth.py

.. highlight:: python

``myplugins/fileauth.py``::

   import hmac
   import logging

   from supysonic.auth import AuthProvider, Identity
   from supysonic.config import Option, Section

   logger = logging.getLogger(__name__)


   class FileAuthSection(Section, section="fileauth"):
       path = Option()


   class FileAuthProvider(AuthProvider):
       name = "file"

       def __init__(self, config):
           self.__path = config.section(FileAuthSection).path

       @property
       def configured(self):
           return self.__path is not None

       def authenticate(self, name, password):
           if not password:
               return None

           # Read at every call, so that changes apply without a restart
           try:
               with open(self.__path, encoding="utf-8") as f:
                   lines = f.read().splitlines()
           except OSError as e:
               logger.warning("Can't read %s: %s", self.__path, e)
               return None

           for line in lines:
               user, sep, stored = line.partition(":")
               if sep and user == name:
                   if hmac.compare_digest(stored.encode(), password.encode()):
                       return Identity(name)
                   return None

           return None


   PROVIDER = FileAuthProvider

.. highlight:: ini

And the configuration enabling it, next to local accounts::

   [plugins]
   auth = local myplugins.fileauth

   [fileauth]
   path = /etc/supysonic/users.txt

The first time someone listed in the file logs in, they get an account owned by
the ``file`` provider, with no particular role; an admin can grant some
afterwards. Removing a line from the file prevents that user from logging in,
but keeps their account, playlists and stars included.
