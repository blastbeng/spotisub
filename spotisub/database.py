"""Spotisub database"""
import uuid
import string
import re
import logging
import threading
from config import Config
from sqlalchemy import create_engine
from sqlalchemy import insert
from sqlalchemy import update
from sqlalchemy import select
from sqlalchemy import delete
from sqlalchemy import Table
from sqlalchemy import Column
from sqlalchemy import Integer
from sqlalchemy import String
from sqlalchemy import MetaData
from sqlalchemy import DateTime
from sqlalchemy import func
from sqlalchemy import text
from sqlalchemy import desc
from sqlalchemy import or_
from sqlalchemy import distinct
from sqlalchemy import collate

VERSION = "0.7.0"
VERSIONS = ["0.3.0-alpha-01",
            "0.3.1",
            "0.3.3",
            "0.3.4",
            "0.3.5",
            "0.3.6",
            "0.3.8",
            "0.3.9",
            "0.3.10",
            "0.3.11",
            "0.3.12",
            "0.3.13",
            "0.3.14",
            "0.4.0",
            "0.4.1",
            "0.4.2",
            "0.4.3",
            "0.4.4",
            "0.4.5",
            "0.4.6",
            "0.4.7",
            "0.4.8",
            "0.4.9",
            "0.4.10",
            "0.4.11",
            "0.4.12",
            "0.4.13",
            "0.5.0",
            "0.6.0",
            "0.7.0"]

SQLITE = 'sqlite'
USER = 'user'
CONFIG_TABLE = 'config_table'
SUBSONIC_SPOTIFY_RELATION = 'subsonic_spotify_relation'
PLAYLIST_INFO = 'playlist_info'
PLAYLIST_OWNER = 'playlist_owner'
SPOTIFY_SONG = 'spotify_song'
SPOTIFY_ARTIST = 'spotify_artist'
SPOTIFY_ALBUM = 'spotify_album'
SPOTIFY_SONG_ARTIST_RELATION = 'spotify_song_artist_relation'


class Database:
    """Spotisub Database class"""
    DB_ENGINE = {
        SQLITE: Config.SQLALCHEMY_DATABASE_PATH + '/{DB}'
    }

    # Main DB Connection Ref Obj
    db_engine = None

    def __init__(self, dbtype, dbname=''):
        """Spotisub Database init"""
        dbtype = dbtype.lower()
        engine_url = self.DB_ENGINE[dbtype].format(DB=dbname)
        self.db_engine = create_engine(engine_url, isolation_level=None)

    metadata = MetaData()

    user = Table(
        USER, metadata, Column(
            'id', Integer, primary_key=True, autoincrement=True), Column(
            'username', String(36), unique=True, index=True, nullable=False), Column(
            'password_hash', String(128), nullable=False))

    config_table = Table(
        CONFIG_TABLE, metadata, Column(
            'id', Integer, primary_key=True, autoincrement=True), Column(
            'name', String(500), unique=True, index=True, nullable=False), Column(
            'value', String(500), nullable=False))

    subsonic_spotify_relation = Table(
        SUBSONIC_SPOTIFY_RELATION, metadata, Column(
            'uuid', String(36), primary_key=True, nullable=False), Column(
            'subsonic_song_id', String(36), nullable=True), Column(
                'subsonic_artist_id', String(36), nullable=True), Column(
                    'spotify_song_uuid', String(36), nullable=True), Column(
                        'playlist_info_uuid', String(36), nullable=False), Column(
            'ignored', Integer, nullable=False, default=0))

    playlist_info = Table(
        PLAYLIST_INFO, metadata, Column(
            'uuid', String(36), primary_key=True, nullable=False), Column(
            'subsonic_playlist_id', String(36), unique=True, nullable=True), Column(
                'subsonic_playlist_name', String(500), unique=True, nullable=False), Column(
                    'spotify_playlist_uri', String(36), nullable=True), Column(
                        'import_arg', String(500), nullable=False), Column(
                            'prefix', String(500), nullable=False), Column(
                                'type', String(36), nullable=False), Column(
            'ignored', Integer, nullable=False, default=0))

    spotify_song = Table(SPOTIFY_SONG, metadata,
                         Column(
                             'uuid',
                             String(36),
                             primary_key=True,
                             nullable=False),
                         Column(
                             'album_uuid', String(36), nullable=False),
                         Column('title', String(500), nullable=False),
                         Column(
                             'spotify_uri',
                             String(500),
                             nullable=False,
                             unique=True),
                         Column(
                             'tms_insert',
                             DateTime(
                                 timezone=True),
                             server_default=func.now(),
                             nullable=False),
                         Column(
                             'tms_update',
                             DateTime(
                                 timezone=True),
                             server_default=func.now(),
                             onupdate=func.now(),
                             nullable=False),
                         Column(
                             'ignored', Integer, nullable=False, default=0)
                         )

    spotify_song_artist_relation = Table(
        SPOTIFY_SONG_ARTIST_RELATION, metadata, Column(
            'uuid',
            String(36),
            primary_key=True,
            nullable=False), Column(
            'song_relation_uuid', String(36), nullable=False), Column(
            'artist_relation_uuid', String(36), nullable=False))

    spotify_artist = Table(SPOTIFY_ARTIST, metadata,
                           Column(
                               'uuid',
                               String(36),
                               primary_key=True,
                               nullable=False),
                           Column('name', String(500), nullable=False),
                           Column(
                               'spotify_uri',
                               String(500),
                               nullable=False,
                               unique=True),
                           Column(
                               'tms_insert',
                               DateTime(
                                   timezone=True),
                               server_default=func.now(),
                               nullable=False),
                           Column(
                               'tms_update',
                               DateTime(
                                   timezone=True),
                               server_default=func.now(),
                               onupdate=func.now(),
                               nullable=False),
                           Column(
                               'ignored', Integer, nullable=False, default=0)
                           )

    spotify_album = Table(SPOTIFY_ALBUM, metadata,
                          Column(
                              'uuid',
                              String(36),
                              primary_key=True,
                              nullable=False),
                          Column('name', String(500), nullable=False),
                          Column(
                              'spotify_uri',
                              String(500),
                              nullable=False,
                              unique=True),
                          Column(
                              'tms_insert',
                              DateTime(
                                  timezone=True),
                              server_default=func.now(),
                              nullable=False),
                          Column(
                              'tms_update',
                              DateTime(
                                  timezone=True),
                              server_default=func.now(),
                              onupdate=func.now(),
                              nullable=False),
                          Column(
                              'ignored', Integer, nullable=False, default=0)
                          )

    playlist_owner = Table(
        PLAYLIST_OWNER, metadata, Column(
            'playlist_info_uuid', String(36), primary_key=True, nullable=False),
        Column('user_id', Integer, nullable=False))


def create_db_tables():
    """Create tables"""
    dbms.metadata.create_all(dbms.db_engine)
    #temp removed, db upgrade will be reimplemented in a future release
    #upgrade()


def upgrade():
    """Upgrade db"""
    upgraded = False
    with dbms.db_engine.connect() as conn:
        fconfig = select_config_by_name(conn, 'VERSION')
        if fconfig is None or fconfig.value not in VERSIONS:
            backup_table(conn, SPOTIFY_SONG)
            backup_table(conn, SPOTIFY_ALBUM)
            backup_table(conn, SPOTIFY_ARTIST)
            backup_table(conn, SPOTIFY_SONG_ARTIST_RELATION)
            backup_table(conn, SUBSONIC_SPOTIFY_RELATION)
            backup_table(conn, PLAYLIST_INFO)
            drop_table(conn, SPOTIFY_SONG)
            drop_table(conn, SPOTIFY_ALBUM)
            drop_table(conn, SPOTIFY_ARTIST)
            drop_table(conn, SPOTIFY_SONG_ARTIST_RELATION)
            drop_table(conn, SUBSONIC_SPOTIFY_RELATION)
            drop_table(conn, PLAYLIST_INFO)
            upgraded = True
        if fconfig is None or fconfig.value != VERSION:
            insert_or_update_config(conn, 'VERSION', VERSION)
            conn.commit()
            upgraded = True
        conn.close()
    if upgraded:
        dbms.metadata.create_all(dbms.db_engine)
        with dbms.db_engine.connect() as conn:
            clone_table_from_bak(conn, SPOTIFY_SONG)
            clone_table_from_bak(conn, SPOTIFY_ALBUM)
            clone_table_from_bak(conn, SPOTIFY_ARTIST)
            clone_table_from_bak(conn, SPOTIFY_SONG_ARTIST_RELATION)
            clone_table_from_bak(conn, SUBSONIC_SPOTIFY_RELATION)
            clone_table_from_bak(conn, PLAYLIST_INFO)
            conn.commit()
            conn.close()


def drop_table(conn, table_name):
    """Drops single table"""
    query = "DROP TABLE IF EXISTS " + table_name
    conn.execute(text(query))


def backup_table(conn, table_name):
    """Backup single table"""
    bak_name = table_name + "_bak"
    query_drop = "DROP TABLE IF EXISTS " + bak_name
    conn.execute(text(query_drop))
    if check_table(conn, table_name) == 1:
        query_alter = "ALTER TABLE " + table_name + " RENAME TO " + bak_name
        conn.execute(text(query_alter))


def check_table(conn, table_name):
    query_check = "SELECT count(name) FROM sqlite_master WHERE type='table' AND name='" + \
        table_name + "'"
    count = conn.execute(text(query_check)).scalar()
    return count


def clone_table_from_bak(conn, table_name):
    """Clone table from bak"""
    if check_table(conn, table_name) == 1:
        bak_name = table_name + "_bak"
        if check_table(conn, bak_name) == 1:
            query = "INSERT INTO " + table_name + " SELECT * FROM " + bak_name
            conn.execute(text(query))


def user_exists():
    """Check if user exists"""
    with dbms.db_engine.connect() as conn:
        stmt = select(dbms.user.c.id)
        stmt.compile()
        cursor = conn.execute(stmt)
        records = cursor.fetchall()

        for row in records:
            cursor.close()
            conn.close()
            return True
        conn.close()

    return False


def select_user_ids():
    """Return the ids of every Spotisub account."""
    user_ids = []
    with dbms.db_engine.connect() as conn:
        stmt = select(dbms.user.c.id)
        stmt = stmt.order_by(dbms.user.c.id)
        stmt.compile()
        cursor = conn.execute(stmt)
        for row in cursor.fetchall():
            user_ids.append(row.id)
        cursor.close()
    return user_ids


def select_username(user_id):
    """Return the username of an account, None when it does not exist."""
    username = None
    if user_id is None:
        return None
    with dbms.db_engine.connect() as conn:
        stmt = select(dbms.user.c.username).where(
            dbms.user.c.id == user_id)
        stmt.compile()
        cursor = conn.execute(stmt)
        for row in cursor.fetchall():
            username = row.username
        cursor.close()
    return username


def insert_song(playlist_info, subsonic_track,
                artist_spotify, track_spotify):
    """Create empty playlist into database"""
    return_dict = None
    with dbms.db_engine.connect() as conn:
        pl_info = insert_playlist_type(
            conn, playlist_info)
        if pl_info is not None:
            return_dict = insert_spotify_song(
                conn, artist_spotify, track_spotify)
            if return_dict["song_uuid"] is not None:
                pl_relation = None
                if subsonic_track is None:
                    pl_relation = insert_playlist_relation(
                        conn, None, None, playlist_info, return_dict["song_uuid"], pl_info.uuid)
                else:
                    track_id = None
                    artist_id = None
                    if "id" in subsonic_track:
                        track_id = subsonic_track["id"]
                    if "artistId" in subsonic_track:
                        artist_id = subsonic_track["artistId"]
                    pl_relation = insert_playlist_relation(
                        conn,
                        track_id,
                        artist_id,
                        playlist_info,
                        return_dict["song_uuid"],
                        pl_info.uuid)

                if pl_relation is not None:
                    return_dict["uuid"] = pl_relation.uuid
                    return_dict["ignored_pl"] = (pl_relation.ignored == 1)
                    return_dict["ignored_whole_pl"] = (pl_info.ignored == 1)
                    conn.commit()
                else:
                    conn.rollback()
                    return None

            else:
                conn.rollback()
                return None
        else:
            conn.rollback()
            return None
        conn.close()
        return return_dict


def create_playlist(playlist_info):
    """Create empty playlist into database"""
    pl_info = None
    with dbms.db_engine.connect() as conn:
        pl_info = insert_playlist_type(
            conn, playlist_info)
        if pl_info is not None:
            conn.commit()
        else:
            conn.rollback()
        conn.close()
    return pl_info


def insert_playlist_type(conn, playlist_info):
    """insert playlist into database"""
    playlist_info_db = None
    if "uuid" in playlist_info and playlist_info["uuid"] is not None:
        playlist_info_db = select_playlist_info_by_uuid_with_conn(
            conn, playlist_info["uuid"])
    if playlist_info_db is None and "name" in playlist_info and playlist_info[
            "name"] is not None:
        playlist_info_db = select_playlist_info_by_name_with_conn(
            conn, playlist_info["name"])
    elif playlist_info_db is None and "import_arg" in playlist_info and playlist_info["import_arg"] is not None:
        playlist_info_db = select_playlist_info_by_arg_with_conn(
            conn, playlist_info["import_arg"])
    subsonic_playlist_id_info = playlist_info[
        "subsonic_playlist_id"] if "subsonic_playlist_id" in playlist_info else None
    if playlist_info_db is None:
        stmt = insert(
            dbms.playlist_info).values(
            uuid=str(uuid.uuid4().hex),
            spotify_playlist_uri=playlist_info["spotify_uri"],
            type=playlist_info["type"],
            subsonic_playlist_id=subsonic_playlist_id_info,
            subsonic_playlist_name=playlist_info["name"],
            import_arg=playlist_info["import_arg"],
            prefix=playlist_info["prefix"].replace("\"", ""))
        stmt.compile()
        conn.execute(stmt)
        logging.info(
            '(%s) Initializing empty playlist %s, to trigger the manual population use the Rescan function.', str(
                threading.current_thread().ident), playlist_info["name"])
        inserted = select_playlist_info_by_name_with_conn(
            conn, playlist_info["name"])
        if inserted is not None:
            set_playlist_owner(
                conn, inserted.uuid, playlist_info.get("owner_id"))
        return inserted
    else:
        stmt = update(
            dbms.playlist_info).where(
            dbms.playlist_info.c.uuid == playlist_info_db.uuid).values(
            spotify_playlist_uri=playlist_info["spotify_uri"],
            type=playlist_info["type"],
            subsonic_playlist_id=subsonic_playlist_id_info,
            subsonic_playlist_name=playlist_info["name"],
            prefix=playlist_info["prefix"].replace("\"", ""))
        stmt.compile()
        conn.execute(stmt)
        set_playlist_owner(
            conn, playlist_info_db.uuid, playlist_info.get("owner_id"))
        return select_playlist_info_by_uuid_with_conn(
            conn, playlist_info_db.uuid)


def set_playlist_owner(conn, playlist_uuid, user_id):
    """Record the owner of a playlist, unless it already has one."""
    if playlist_uuid is None or user_id is None:
        return
    stmt = select(dbms.playlist_owner.c.user_id).where(
        dbms.playlist_owner.c.playlist_info_uuid == playlist_uuid)
    stmt.compile()
    cursor = conn.execute(stmt)
    existing = cursor.fetchall()
    cursor.close()
    if existing:
        return
    stmt = insert(dbms.playlist_owner).values(
        playlist_info_uuid=playlist_uuid, user_id=user_id)
    stmt.compile()
    conn.execute(stmt)


def select_playlist_owner(playlist_uuid):
    """Return the id of the user owning a playlist, None when it is shared."""
    owner_id = None
    with dbms.db_engine.connect() as conn:
        stmt = select(dbms.playlist_owner.c.user_id).where(
            dbms.playlist_owner.c.playlist_info_uuid == playlist_uuid)
        stmt.compile()
        cursor = conn.execute(stmt)
        for row in cursor.fetchall():
            owner_id = row.user_id
        cursor.close()
    return owner_id


def is_playlist_visible(playlist_uuid, user_id):
    """True when a user may see a playlist.

    Playlists created before multi-user support (and playlists created
    outside a user context) have no owner row: they stay visible to
    everybody, so enabling the feature never hides an existing library.
    """
    if user_id is None:
        return True
    owner_id = select_playlist_owner(playlist_uuid)
    return owner_id is None or owner_id == user_id


def _filter_by_owner(stmt, user_id):
    """Restrict a playlist_info statement to the playlists a user may see."""
    stmt = stmt.outerjoin(
        dbms.playlist_owner,
        dbms.playlist_owner.c.playlist_info_uuid == dbms.playlist_info.c.uuid)
    if user_id is not None:
        stmt = stmt.where(or_(
            dbms.playlist_owner.c.user_id.is_(None),
            dbms.playlist_owner.c.user_id == user_id))
    return stmt


def visible_playlist_uuids(user_id):
    """Return a subquery with the uuids of the playlists a user may see."""
    stmt = select(dbms.playlist_info.c.uuid)
    return _filter_by_owner(stmt, user_id).subquery()


def select_ignore_playlist_by_name(name):
    """select spotify artists by uuid"""
    value = None
    with dbms.db_engine.connect() as conn:
        stmt = select(
            dbms.playlist_info.c.ignored).where(
            dbms.playlist_info.c.subsonic_playlist_name == name)
        stmt.compile()
        cursor = conn.execute(stmt)
        records = cursor.fetchall()

        for row in records:
            value = row.ignored
        cursor.close()

    return value


def select_playlist_info_by_name(name):
    """select spotify artists by uuid"""
    with dbms.db_engine.connect() as conn:
        value = None
        stmt = select(
            dbms.playlist_info.c.uuid,
            dbms.playlist_info.c.subsonic_playlist_id,
            dbms.playlist_info.c.subsonic_playlist_name,
            dbms.playlist_info.c.spotify_playlist_uri,
            dbms.playlist_info.c.ignored,
            dbms.playlist_info.c.type,
            dbms.playlist_info.c.import_arg).where(
            dbms.playlist_info.c.subsonic_playlist_name == name)
        stmt.compile()
        cursor = conn.execute(stmt)
        records = cursor.fetchall()

        for row in records:
            value = row
        cursor.close()
        conn.close()

    return value


def select_distinct_type_name(user_id=None):
    """select spotify artists by uuid"""
    values = []
    with dbms.db_engine.connect() as conn:
        value = None
        stmt = select(
            distinct(dbms.playlist_info.c.type))
        stmt = _filter_by_owner(stmt, user_id)
        stmt.compile()
        cursor = conn.execute(stmt)
        records = cursor.fetchall()

        for row in records:
            values.append(row.type)
        cursor.close()
        conn.close()

    return values


def select_playlist_info_by_name_with_conn(conn, name):
    """select spotify artists by uuid"""
    value = None
    stmt = select(
        dbms.playlist_info.c.uuid,
        dbms.playlist_info.c.subsonic_playlist_id,
        dbms.playlist_info.c.subsonic_playlist_name,
        dbms.playlist_info.c.spotify_playlist_uri,
        dbms.playlist_info.c.ignored,
        dbms.playlist_info.c.type,
        dbms.playlist_info.c.import_arg).where(
        dbms.playlist_info.c.subsonic_playlist_name == name)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def select_playlist_info_by_arg(arg):
    """select spotify artists by arg"""
    with dbms.db_engine.connect() as conn:
        value = None
        stmt = select(
            dbms.playlist_info.c.uuid,
            dbms.playlist_info.c.subsonic_playlist_id,
            dbms.playlist_info.c.subsonic_playlist_name,
            dbms.playlist_info.c.spotify_playlist_uri,
            dbms.playlist_info.c.ignored,
            dbms.playlist_info.c.type,
            dbms.playlist_info.c.import_arg).where(
            dbms.playlist_info.c.import_arg == arg)
        stmt.compile()
        cursor = conn.execute(stmt)
        records = cursor.fetchall()

        for row in records:
            value = row
        cursor.close()
        conn.close()

    return value


def select_playlist_info_by_arg_with_conn(conn, arg):
    """select spotify artists by arg"""
    value = None
    stmt = select(
        dbms.playlist_info.c.uuid,
        dbms.playlist_info.c.subsonic_playlist_id,
        dbms.playlist_info.c.subsonic_playlist_name,
        dbms.playlist_info.c.spotify_playlist_uri,
        dbms.playlist_info.c.ignored,
        dbms.playlist_info.c.type,
        dbms.playlist_info.c.import_arg).where(
        dbms.playlist_info.c.import_arg == arg)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def select_playlist_info_by_type(type, user_id=None):
    """select spotify artists by uuid"""
    records = []
    with dbms.db_engine.connect() as conn:
        value = None
        stmt = select(
            dbms.playlist_info.c.uuid,
            dbms.playlist_info.c.subsonic_playlist_id,
            dbms.playlist_info.c.subsonic_playlist_name,
            dbms.playlist_info.c.spotify_playlist_uri,
            dbms.playlist_info.c.ignored,
            dbms.playlist_info.c.type,
            dbms.playlist_info.c.import_arg).where(
            dbms.playlist_info.c.type == type)
        stmt = _filter_by_owner(stmt, user_id)
        stmt.compile()
        cursor = conn.execute(stmt)
        records = cursor.fetchall()
        cursor.close()
        conn.close()

    return records


def select_playlist_info_by_uuid(uuid):
    """select spotify playlists by uuid"""
    with dbms.db_engine.connect() as conn:
        value = None
        stmt = select(
            dbms.playlist_info.c.uuid,
            dbms.playlist_info.c.subsonic_playlist_id,
            dbms.playlist_info.c.subsonic_playlist_name,
            dbms.playlist_info.c.spotify_playlist_uri,
            dbms.playlist_info.c.ignored,
            dbms.playlist_info.c.type,
            dbms.playlist_info.c.import_arg).where(
            dbms.playlist_info.c.uuid == uuid)
        stmt.compile()
        cursor = conn.execute(stmt)
        records = cursor.fetchall()

        for row in records:
            value = row
        cursor.close()
        conn.close()
    return value


def select_playlist_info_by_uuid_with_conn(conn, uuid):
    """select spotify artists by uuid"""
    value = None
    stmt = select(
        dbms.playlist_info.c.uuid,
        dbms.playlist_info.c.subsonic_playlist_id,
        dbms.playlist_info.c.subsonic_playlist_name,
        dbms.playlist_info.c.spotify_playlist_uri,
        dbms.playlist_info.c.ignored,
        dbms.playlist_info  .c.type,
        dbms.playlist_info.c.import_arg).where(
        dbms.playlist_info.c.uuid == uuid)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()
    return value


def delete_playlist_relation_by_id(playlist_id: str):
    """delete playlist from database"""
    with dbms.db_engine.connect() as conn:
        pl_info = select_playlist_info_by_subsonic_id_with_conn(
            conn, playlist_id)
        if pl_info is not None:
            stmt1 = delete(dbms.subsonic_spotify_relation).where(
                dbms.subsonic_spotify_relation.c.playlist_info_uuid == pl_info.uuid)
            stmt1.compile()
            stmt2 = delete(dbms.playlist_info).where(
                dbms.playlist_info.c.subsonic_playlist_id == playlist_id)
            stmt2.compile()
            conn.execute(stmt1)
            conn.execute(stmt2)
            conn.commit()
        conn.close()


def delete_song_relation(playlist_id: str, subsonic_track):
    """delete playlist from database"""

    if "id" in subsonic_track:
        stmt = None
        if "artistId" in subsonic_track:
            stmt = delete(dbms.subsonic_spotify_relation).where(
                dbms.subsonic_spotify_relation.c.subsonic_playlist_id == playlist_id,
                dbms.subsonic_spotify_relation.c.subsonic_song_id == subsonic_track["id"],
                dbms.subsonic_spotify_relation.c.subsonic_artist_id == subsonic_track["artistId"])
        else:
            stmt = delete(dbms.subsonic_spotify_relation).where(
                dbms.subsonic_spotify_relation.c.subsonic_playlist_id == playlist_id,
                dbms.subsonic_spotify_relation.c.subsonic_song_id == subsonic_track["id"])

        stmt.compile()
        with dbms.db_engine.connect() as conn:
            conn.execute(stmt)
            conn.commit()
            conn.close()


def insert_playlist_relation(
        conn,
        subsonic_song_id,
        subsonic_artist_id,
        playlist_info,
        spotify_song_uuid,
        pl_info_uuid):
    """insert playlist into database"""
    old_relation = select_playlist_relation(
        conn,
        subsonic_song_id,
        subsonic_artist_id,
        spotify_song_uuid,
        pl_info_uuid)
    if old_relation is None:
        stmt = insert(
            dbms.subsonic_spotify_relation).values(
            uuid=str(uuid.uuid4().hex),
            subsonic_song_id=subsonic_song_id,
            subsonic_artist_id=subsonic_artist_id,
            spotify_song_uuid=spotify_song_uuid,
            playlist_info_uuid=pl_info_uuid)
        stmt.compile()
        conn.execute(stmt)
        return select_playlist_relation(
            conn,
            subsonic_song_id,
            subsonic_artist_id,
            spotify_song_uuid,
            pl_info_uuid)
    else:
        stmt = update(
            dbms.subsonic_spotify_relation).where(
            dbms.subsonic_spotify_relation.c.uuid == old_relation.uuid,
            dbms.subsonic_spotify_relation.c.playlist_info_uuid == pl_info_uuid).values(
            subsonic_song_id=subsonic_song_id,
            subsonic_artist_id=subsonic_artist_id,
            spotify_song_uuid=spotify_song_uuid)
        stmt.compile()
        conn.execute(stmt)
        return select_playlist_relation_by_uuid(old_relation.uuid)


def select_playlist_info_by_subsonic_id_with_conn(
        conn, subsonic_playlist_uuid):
    """select spotify artists by uuid"""
    value = None
    stmt = select(
        dbms.playlist_info.c.uuid,
        dbms.playlist_info.c.subsonic_playlist_id,
        dbms.playlist_info.c.subsonic_playlist_name,
        dbms.playlist_info.c.spotify_playlist_uri,
        dbms.playlist_info.c.ignored,
        dbms.playlist_info.c.type).where(
        dbms.playlist_info.c.subsonic_playlist_id == subsonic_playlist_uuid)

    stmt = stmt.group_by(
        dbms.playlist_info.c.uuid)

    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def select_playlist_info_by_subsonic_id(subsonic_playlist_uuid):
    """select spotify artists by uuid"""
    value = None
    with dbms.db_engine.connect() as conn:
        stmt = select(
            dbms.playlist_info.c.uuid,
            dbms.playlist_info.c.subsonic_playlist_id,
            dbms.playlist_info.c.subsonic_playlist_name,
            dbms.playlist_info.c.spotify_playlist_uri,
            dbms.playlist_info.c.ignored,
            dbms.playlist_info.c.type).where(
            dbms.playlist_info.c.subsonic_playlist_id == subsonic_playlist_uuid)

        stmt = stmt.group_by(
            dbms.playlist_info.c.uuid)

        stmt.compile()
        cursor = conn.execute(stmt)
        records = cursor.fetchall()

        for row in records:
            value = row
        cursor.close()
        conn.close()

    return value


def select_playlist_relation(
        conn,
        subsonic_song_id,
        subsonic_artist_id,
        spotify_song_uuid,
        pl_info_uuid):
    value = None
    """select playlist relation"""
    stmt = select(
        dbms.subsonic_spotify_relation.c.uuid,
        dbms.subsonic_spotify_relation.c.subsonic_song_id,
        dbms.subsonic_spotify_relation.c.subsonic_artist_id,
        dbms.subsonic_spotify_relation.c.spotify_song_uuid,
        dbms.subsonic_spotify_relation.c.ignored).where(
        dbms.subsonic_spotify_relation.c.subsonic_song_id == subsonic_song_id,
        dbms.subsonic_spotify_relation.c.subsonic_artist_id == subsonic_artist_id,
        dbms.subsonic_spotify_relation.c.playlist_info_uuid == pl_info_uuid,
        dbms.subsonic_spotify_relation.c.spotify_song_uuid == spotify_song_uuid)
    stmt.compile()

    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def select_playlist_relation_by_uuid(uuid):
    value = None
    """select playlist relation"""
    with dbms.db_engine.connect() as conn:
        stmt = select(dbms.subsonic_spotify_relation.c.uuid,
                      dbms.subsonic_spotify_relation.c.subsonic_song_id,
                      dbms.subsonic_spotify_relation.c.subsonic_artist_id,
                      dbms.subsonic_spotify_relation.c.spotify_song_uuid,
                      dbms.subsonic_spotify_relation.c.ignored).where(
            dbms.subsonic_spotify_relation.c.uuid == uuid)
        stmt.compile()

        cursor = conn.execute(stmt)
        records = cursor.fetchall()

        for row in records:
            value = row
        cursor.close()

    return value


def select_all_songs(
        conn_ext=None,
        missing_only=False,
        page=None,
        limit=None,
        order=None,
        asc=None,
        search=None,
        song_uuid=None,
        subsonic_song_id=None,
        playlist_uuid=None,
        user_id=None):
    """select playlists from database"""
    records = []
    stmt = None
    with conn_ext if conn_ext is not None else dbms.db_engine.connect() as conn:
        stmt = select(
            dbms.playlist_info.c.uuid,
            dbms.subsonic_spotify_relation.c.subsonic_song_id,
            dbms.subsonic_spotify_relation.c.uuid.label('relation_uuid'),
            dbms.subsonic_spotify_relation.c.subsonic_artist_id,
            dbms.playlist_info.c.subsonic_playlist_id,
            dbms.playlist_info.c.subsonic_playlist_name,
            dbms.subsonic_spotify_relation.c.spotify_song_uuid,
            dbms.playlist_info.c.type,
            dbms.playlist_info.c.ignored.label('ignored_whole_pl'),
            dbms.subsonic_spotify_relation.c.ignored.label('ignored_pl'),
            dbms.spotify_song.c.ignored,
            dbms.spotify_song.c.title.label('spotify_song_title'),
            dbms.spotify_song.c.spotify_uri.label('spotify_song_uri'),
            dbms.spotify_song.c.album_uuid.label('spotify_album_uuid'),
            dbms.spotify_album.c.spotify_uri.label('spotify_album_uri'),
            dbms.spotify_album.c.name.label('spotify_album_name'),
            dbms.spotify_album.c.ignored.label('spotify_album_ignored'),
            func.group_concat(dbms.spotify_artist.c.name).label(
                'spotify_artist_names'),
            func.group_concat(dbms.spotify_artist.c.uuid).label(
                'spotify_artist_uuids'),
            func.group_concat(dbms.spotify_artist.c.ignored).label(
                'spotify_artist_ignored'),
            dbms.spotify_song.c.tms_insert)
        stmt = stmt.join(
            dbms.subsonic_spotify_relation,
            dbms.subsonic_spotify_relation.c.playlist_info_uuid == dbms.playlist_info.c.uuid,
            isouter=True)
        stmt = stmt.join(
            dbms.spotify_song,
            dbms.subsonic_spotify_relation.c.spotify_song_uuid == dbms.spotify_song.c.uuid,
            isouter=True)
        stmt = stmt.join(
            dbms.spotify_album,
            dbms.spotify_song.c.album_uuid == dbms.spotify_album.c.uuid,
            isouter=True)
        stmt = stmt.join(
            dbms.spotify_song_artist_relation,
            dbms.spotify_song.c.uuid == dbms.spotify_song_artist_relation.c.song_relation_uuid,
            isouter=True)
        stmt = stmt.join(
            dbms.spotify_artist,
            dbms.spotify_song_artist_relation.c.artist_relation_uuid == dbms.spotify_artist.c.uuid,
            isouter=True)
        if user_id is not None:
            stmt = stmt.where(dbms.playlist_info.c.uuid.in_(
                select(visible_playlist_uuids(user_id).c.uuid)))
        if missing_only:
            stmt = stmt.where(
                dbms.subsonic_spotify_relation.c.subsonic_song_id == None,
                dbms.subsonic_spotify_relation.c.subsonic_artist_id == None)
        if song_uuid is not None:
            stmt = stmt.where(
                dbms.spotify_song.c.uuid == song_uuid)
        if subsonic_song_id is not None:
            stmt = stmt.where(
                dbms.subsonic_spotify_relation.c.subsonic_song_id == subsonic_song_id)
        if playlist_uuid is not None:
            stmt = stmt.where(
                dbms.playlist_info.c.uuid == playlist_uuid)
        if search is not None:
            stmt = stmt.filter(
                or_(
                    dbms.spotify_song.c.title.ilike(
                        f'%{search}%'),
                    dbms.spotify_album.c.name.ilike(
                        f'%{search}%'),
                    dbms.spotify_artist.c.name.ilike(
                        f'%{search}%'),
                    dbms.playlist_info.c.subsonic_playlist_name.ilike(
                        f'%{search}%')))

        stmt = limit_and_order_stmt(
            stmt, page=page, limit=limit, order=order, asc=asc)

        stmt = stmt.group_by(
            dbms.subsonic_spotify_relation.c.spotify_song_uuid,
            dbms.playlist_info.c.subsonic_playlist_name)
        stmt.compile()
        cursor = conn.execute(stmt)
        records = cursor.fetchall()

        cursor.close()

        count = count_songs(
            conn,
            missing_only=missing_only,
            search=search,
            song_uuid=song_uuid,
            subsonic_song_id=subsonic_song_id,
            playlist_uuid=playlist_uuid,
            user_id=user_id)
        if conn_ext is None:
            conn.close()

    return records, count


def count_songs(
        conn,
        missing_only=False,
        search=None,
        song_uuid=None,
        subsonic_song_id=None,
        playlist_uuid=None,
        is_outer=True,
        user_id=None):
    """select playlists from database"""
    stmt = select(
        dbms.playlist_info.c.uuid)
    stmt = stmt.join(
        dbms.subsonic_spotify_relation,
        dbms.subsonic_spotify_relation.c.playlist_info_uuid == dbms.playlist_info.c.uuid,
        isouter=is_outer)
    stmt = stmt.join(
        dbms.spotify_song,
        dbms.subsonic_spotify_relation.c.spotify_song_uuid == dbms.spotify_song.c.uuid,
        isouter=is_outer)
    stmt = stmt.join(
        dbms.spotify_album,
        dbms.spotify_song.c.album_uuid == dbms.spotify_album.c.uuid,
        isouter=is_outer)
    stmt = stmt.join(
        dbms.spotify_song_artist_relation,
        dbms.spotify_song.c.uuid == dbms.spotify_song_artist_relation.c.song_relation_uuid,
        isouter=is_outer)
    stmt = stmt.join(
        dbms.spotify_artist,
        dbms.spotify_song_artist_relation.c.artist_relation_uuid == dbms.spotify_artist.c.uuid,
        isouter=is_outer)
    if user_id is not None:
        stmt = stmt.where(dbms.playlist_info.c.uuid.in_(
            select(visible_playlist_uuids(user_id).c.uuid)))
    if missing_only:
        stmt = stmt.where(
            dbms.subsonic_spotify_relation.c.subsonic_song_id == None,
            dbms.subsonic_spotify_relation.c.subsonic_artist_id == None)
    if song_uuid is not None:
        stmt = stmt.where(
            dbms.spotify_song.c.uuid == song_uuid)
    if subsonic_song_id is not None:
        stmt = stmt.where(
            dbms.subsonic_spotify_relation.c.subsonic_song_id == subsonic_song_id)
    if playlist_uuid is not None:
        stmt = stmt.where(
            dbms.playlist_info.c.uuid == playlist_uuid)
    if search is not None:
        stmt = stmt.filter(
            or_(
                dbms.spotify_song.c.title.ilike(
                    f'%{search}%'),
                dbms.spotify_album.c.name.ilike(
                    f'%{search}%'),
                dbms.spotify_artist.c.name.ilike(
                    f'%{search}%'),
                dbms.playlist_info.c.subsonic_playlist_name.ilike(
                    f'%{search}%')))

    stmt = stmt.group_by(
        dbms.subsonic_spotify_relation.c.spotify_song_uuid,
        dbms.playlist_info.c.subsonic_playlist_name)

    stmt = select(func.count()).select_from(stmt.subquery())

    stmt.compile()
    count = conn.execute(stmt).scalar()

    return count


def select_spotify_artists_by_uuid(conn, c_uuid):
    """select spotify artists by uuid"""
    value = None
    stmt = select(
        dbms.spotify_artist.c.uuid,
        dbms.spotify_artist.c.name,
        dbms.spotify_artist.c.spotify_uri).where(
        dbms.spotify_artist.c.uuid == c_uuid)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def insert_spotify_song(conn, artist_spotify, track_spotify):
    """insert spotify song"""
    return_dict = {}
    return_dict["song_uuid"] = None
    return_dict["song_ignored"] = False
    return_dict["ignored_pl"] = False
    return_dict["album_ignored"] = False
    return_dict["artist_ignored"] = False
    song_db = select_spotify_song_by_uri(conn, track_spotify["uri"])
    song_uuid = None
    if song_db is None:
        album = None
        if "album" in track_spotify:
            album = insert_spotify_album(conn, track_spotify["album"])
        if album is not None:
            return_dict["album_ignored"] = (album.ignored == 1)
            stmt = insert(
                dbms.spotify_song).values(
                uuid=str(uuid.uuid4().hex),
                album_uuid=album.uuid,
                title=track_spotify["name"],
                spotify_uri=track_spotify["uri"])
            stmt.compile()
            conn.execute(stmt)
            song_db = select_spotify_song_by_uri(conn, track_spotify["uri"])
            return_dict["song_uuid"] = song_db.uuid
            return_dict["song_ignored"] = False
    elif song_db is not None and song_db.uuid is not None:
        return_dict["song_uuid"] = song_db.uuid
        return_dict["song_ignored"] = (song_db.ignored == 1)

    if return_dict["song_uuid"] is not None:
        artist = insert_spotify_artist(conn, artist_spotify)
        if artist is not None:
            return_dict["artist_ignored"] = (artist.ignored == 1)
            insert_spotify_song_artist_relation(
                conn, return_dict["song_uuid"], artist.uuid)
    return return_dict


def select_spotify_song_by_uri(conn, spotify_uri: str):
    """select spotify song by uri"""
    value = None
    stmt = select(
        dbms.spotify_song.c.uuid,
        dbms.spotify_song.c.spotify_uri,
        dbms.spotify_song.c.title,
        dbms.spotify_song.c.ignored).where(
        dbms.spotify_song.c.spotify_uri == spotify_uri)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def select_spotify_song_by_uuid(conn, uuid: str):
    """select spotify song by uri"""
    value = None
    stmt = select(
        dbms.spotify_song.c.uuid,
        dbms.spotify_song.c.spotify_uri,
        dbms.spotify_song.c.title,
        dbms.spotify_song.c.ignored).where(
        dbms.spotify_song.c.uuid == uuid)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def insert_spotify_artist(conn, artist_spotify):
    """insert spotify artist"""
    artist_db = select_spotify_artist_by_uri(conn, artist_spotify["uri"])
    if artist_db is None:
        stmt = insert(
            dbms.spotify_artist).values(
            uuid=str(uuid.uuid4().hex),
            name=artist_spotify["name"],
            spotify_uri=artist_spotify["uri"])
        stmt.compile()
        conn.execute(stmt)
        return select_spotify_artist_by_uri(conn, artist_spotify["uri"])
    return artist_db


def insert_spotify_album(conn, album_spotify):
    """insert spotify artist"""
    album = select_spotify_album_by_uri(conn, album_spotify["uri"])
    if album is None:
        stmt = insert(
            dbms.spotify_album).values(
            uuid=str(uuid.uuid4().hex),
            name=album_spotify["name"],
            spotify_uri=album_spotify["uri"])
        stmt.compile()
        conn.execute(stmt)
        return select_spotify_album_by_uri(conn, album_spotify["uri"])
    return album


def select_spotify_album_by_uri(conn, spotify_uri: str):
    """select spotify artist by uri"""
    value = None
    stmt = select(
        dbms.spotify_album.c.uuid,
        dbms.spotify_album.c.name,
        dbms.spotify_album.c.spotify_uri,
        dbms.spotify_album.c.ignored).where(
        dbms.spotify_album.c.spotify_uri == spotify_uri)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def select_spotify_album_by_uuid(conn, uuid: str):
    """select spotify artist by uri"""
    value = None
    stmt = select(
        dbms.spotify_album.c.uuid,
        dbms.spotify_album.c.name,
        dbms.spotify_album.c.spotify_uri,
        dbms.spotify_album.c.ignored).where(
        dbms.spotify_album.c.uuid == uuid)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def select_spotify_artist_by_uri(conn, spotify_uri: str):
    """select spotify artist by uri"""
    value = None
    stmt = select(
        dbms.spotify_artist.c.uuid,
        dbms.spotify_artist.c.name,
        dbms.spotify_artist.c.spotify_uri,
        dbms.spotify_artist.c.ignored).where(
        dbms.spotify_artist.c.spotify_uri == spotify_uri)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def get_artist_and_songs(uuid: str, page=None,
                         limit=None, order=None, asc=None):
    songs = None
    artist = None
    count = 0
    with dbms.db_engine.connect() as conn:
        artist = select_spotify_artist_by_uuid(conn, uuid)
        songs = select_songs_by_artist_uuid(
            conn, uuid, page=page, limit=limit, order=order, asc=asc)
        count = select_count_songs_by_artist_uuid(conn, uuid)
        conn.close()
    return artist, songs, count


def get_album_and_songs(uuid: str, page=None,
                        limit=None, order=None, asc=None):
    songs = None
    album = None
    count = 0
    with dbms.db_engine.connect() as conn:
        album = select_spotify_album_by_uuid(conn, uuid)
        songs = select_songs_by_album_uuid(
            conn, uuid, page=page, limit=limit, order=order, asc=asc)
        count = select_count_songs_by_album_uuid(conn, uuid)
        conn.close()
    return album, songs, count


def get_song_and_playlists(uuid: str, page=None,
                           limit=None, order=None, asc=None):
    songs = None
    artist = None
    count = 0
    with dbms.db_engine.connect() as conn:
        song = select_spotify_song_by_uuid(conn, uuid)
        playlists, count = select_all_songs(
            conn_ext=conn, page=page, limit=limit, order=order, asc=asc, song_uuid=uuid)
        conn.close()
    return song, playlists, count


def select_spotify_artist_by_uuid(conn, uuid: str):
    """select spotify artist by uri"""
    value = None
    stmt = select(
        dbms.spotify_artist.c.uuid,
        dbms.spotify_artist.c.name,
        dbms.spotify_artist.c.spotify_uri,
        dbms.spotify_artist.c.ignored).where(
        dbms.spotify_artist.c.uuid == uuid)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def select_config_by_name(conn, name: str):
    """select spotify artist by uri"""
    value = None
    stmt = select(
        dbms.config_table.c.value).where(
        dbms.config_table.c.name == name)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def insert_or_update_config(conn, name: str, value: str):
    """select spotify artist by uri"""
    fconfig = select_config_by_name(conn, name)
    stmt = None
    if fconfig is None:
        stmt = insert(
            dbms.config_table).values(
            name=name,
            value=value)
    else:
        stmt = update(
            dbms.config_table).where(
            dbms.config_table.c.name == name).values(
            value=value)
    stmt.compile()
    conn.execute(stmt)


def insert_spotify_song_artist_relation(
        conn, song_uuid: int, artist_uuid: int):
    """insert spotify song artist relation"""
    if select_spotify_song_artist_relation(
            conn, song_uuid, artist_uuid) is None:
        stmt = insert(
            dbms.spotify_song_artist_relation).values(
            uuid=str(uuid.uuid4().hex),
            song_relation_uuid=song_uuid,
            artist_relation_uuid=artist_uuid)
        stmt.compile()
        conn.execute(stmt)
        conn.commit()


def select_spotify_song_artist_relation(
        conn, song_uuid: int, artist_uuid: int):
    """select spotify song artist relation"""
    value = None
    stmt = select(
        dbms.spotify_song_artist_relation.c.song_relation_uuid,
        dbms.spotify_song_artist_relation.c.artist_relation_uuid).where(
        dbms.spotify_song_artist_relation.c.song_relation_uuid == song_uuid,
        dbms.spotify_song_artist_relation.c.artist_relation_uuid == artist_uuid)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    for row in records:
        value = row
    cursor.close()

    return value


def select_spotify_song_artists_relation_by_song_uuid(
        conn, song_uuid: int):
    """select spotify song artist relation by song uuid"""
    stmt = select(dbms.spotify_song_artist_relation.c.artist_relation_uuid).where(
        dbms.spotify_song_artist_relation.c.song_relation_uuid == song_uuid)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    cursor.close()

    return records


ORDER_COLUMN_PATTERN = re.compile(r'^([a-z][a-z0-9_]*)\.([a-z][a-z0-9_]*)$')


def resolve_order_column(order):
    """Return order when it names a real column, otherwise None.

    The sort column arrives from the URL and is interpolated into a raw SQL
    fragment, so accepting an arbitrary value means accepting arbitrary SQL.
    Only "table.column" pairs that exist in the schema are allowed through.
    """
    if not order:
        return None
    match = ORDER_COLUMN_PATTERN.match(order)
    if match is None:
        logging.warning(
            '(%s) Ignoring invalid sort column: %r',
            str(threading.current_thread().ident), order)
        return None
    table_name, column_name = match.groups()
    table = dbms.metadata.tables.get(table_name)
    if table is None or column_name not in table.columns:
        logging.warning(
            '(%s) Ignoring unknown sort column: %r',
            str(threading.current_thread().ident), order)
        return None
    return order


def limit_and_order_stmt(stmt, page=None, limit=None, order=None, asc=None):
    if page is not None and limit is not None:
        stmt = stmt.limit(limit).offset(page * limit)
    order = resolve_order_column(order)
    if order is not None:
        order = "case when " + order + " is null then 1 else 0 end, " + order
        if asc:
            stmt = stmt.order_by(collate(text(order), 'NOCASE'))
        else:
            stmt = stmt.order_by(desc(collate(text(order), 'NOCASE')))
    return stmt


def _songs_by_artist_uuid_stmt(artist_uuid: int):
    """build the join used both by the artist page and by its row count"""
    return select(
        dbms.spotify_song_artist_relation.c.song_relation_uuid,
        dbms.spotify_song.c.uuid,
        dbms.spotify_song.c.spotify_uri,
        dbms.spotify_song.c.title,
        dbms.spotify_song.c.album_uuid,
        dbms.spotify_song.c.ignored,
        dbms.playlist_info.c.ignored.label('ignored_whole_pl'),
        dbms.spotify_album.c.name.label('album_name'),
        dbms.spotify_album.c.ignored.label('spotify_album_ignored'),
        dbms.subsonic_spotify_relation.c.uuid.label(
            'subsonic_spotify_relation_uuid'),
        dbms.subsonic_spotify_relation.c.subsonic_song_id,
        dbms.playlist_info.c.subsonic_playlist_name,
        dbms.playlist_info.c.subsonic_playlist_id,
        dbms.playlist_info.c.uuid.label('playlist_info_uuid'),
        dbms.subsonic_spotify_relation.c.ignored.label('ignored_pl'),
        dbms.subsonic_spotify_relation.c.uuid.label('relation_uuid'),
        func.group_concat(
            dbms.spotify_artist.c.name).label('spotify_artist_names'),
        func.group_concat(
            dbms.spotify_artist.c.uuid).label('spotify_artist_uuids'),
        func.group_concat(
                dbms.spotify_artist.c.ignored).label('spotify_artist_ignored')).join(
                    dbms.subsonic_spotify_relation,
                    dbms.subsonic_spotify_relation.c.spotify_song_uuid == dbms.spotify_song.c.uuid).join(
                        dbms.spotify_album,
                        dbms.spotify_song.c.album_uuid == dbms.spotify_album.c.uuid).join(
                            dbms.spotify_artist,
                            dbms.spotify_artist.c.uuid == dbms.spotify_song_artist_relation.c.artist_relation_uuid).join(
                                dbms.spotify_song_artist_relation,
                                dbms.spotify_song.c.uuid == dbms.spotify_song_artist_relation.c.song_relation_uuid).join(
                                    dbms.playlist_info,
                                    dbms.playlist_info.c.uuid == dbms.subsonic_spotify_relation.c.playlist_info_uuid).where(
        dbms.spotify_song_artist_relation.c.artist_relation_uuid == artist_uuid)


def select_songs_by_artist_uuid(
        conn, artist_uuid: int, page=None, limit=None, order=None, asc=None):
    """select spotify song artist relation by artist uuid"""
    stmt = _songs_by_artist_uuid_stmt(artist_uuid)

    stmt = limit_and_order_stmt(
        stmt,
        page=page,
        limit=limit,
        order=order,
        asc=asc)

    stmt = stmt.group_by(
        dbms.subsonic_spotify_relation.c.spotify_song_uuid,
        dbms.playlist_info.c.subsonic_playlist_name)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    cursor.close()

    return records


def select_count_songs_by_artist_uuid(conn, artist_uuid):
    """select spotify song artist relation by artist uuid"""
    stmt = _songs_by_artist_uuid_stmt(artist_uuid).group_by(
        dbms.subsonic_spotify_relation.c.spotify_song_uuid,
        dbms.playlist_info.c.subsonic_playlist_name)

    stmt.compile()

    stmt = select(func.count()).select_from(stmt.subquery())
    count = conn.execute(stmt).scalar()
    conn.close()

    return count


def select_songs_by_album_uuid(
        conn, album_uuid: int, page=None, limit=None, order=None, asc=None):
    """select spotify song artist relation by album uuid"""
    stmt = select(
        dbms.spotify_song_artist_relation.c.song_relation_uuid,
        dbms.spotify_song.c.uuid,
        dbms.spotify_song.c.spotify_uri,
        dbms.spotify_song.c.title,
        dbms.spotify_song.c.album_uuid,
        dbms.spotify_song.c.ignored,
        dbms.playlist_info.c.ignored.label('ignored_whole_pl'),
        dbms.spotify_album.c.name.label('album_name'),
        dbms.spotify_album.c.ignored.label('spotify_album_ignored'),
        dbms.subsonic_spotify_relation.c.subsonic_song_id,
        dbms.subsonic_spotify_relation.c.ignored.label('ignored_pl'),
        dbms.playlist_info.c.subsonic_playlist_name,
        dbms.playlist_info.c.subsonic_playlist_id,
        dbms.playlist_info.c.uuid.label('playlist_info_uuid'),
        dbms.subsonic_spotify_relation.c.uuid.label('relation_uuid'),
        func.group_concat(
            dbms.spotify_artist.c.name).label('spotify_artist_names'),
        func.group_concat(
            dbms.spotify_artist.c.uuid).label('spotify_artist_uuids'),
        func.group_concat(
                dbms.spotify_artist.c.ignored).label('spotify_artist_ignored')).join(
                    dbms.subsonic_spotify_relation,
                    dbms.subsonic_spotify_relation.c.spotify_song_uuid == dbms.spotify_song.c.uuid).join(
                        dbms.spotify_album,
                        dbms.spotify_song.c.album_uuid == dbms.spotify_album.c.uuid).join(
                            dbms.spotify_song_artist_relation,
                            dbms.spotify_song.c.uuid == dbms.spotify_song_artist_relation.c.song_relation_uuid).join(
                                dbms.spotify_artist,
                                dbms.spotify_artist.c.uuid == dbms.spotify_song_artist_relation.c.artist_relation_uuid).join(
                                    dbms.playlist_info,
                                    dbms.playlist_info.c.uuid == dbms.subsonic_spotify_relation.c.playlist_info_uuid).where(
        dbms.spotify_song.c.album_uuid == album_uuid)

    stmt = limit_and_order_stmt(
        stmt,
        page=page,
        limit=limit,
        order=order,
        asc=asc)

    stmt = stmt.group_by(
        dbms.subsonic_spotify_relation.c.spotify_song_uuid,
        dbms.playlist_info.c.subsonic_playlist_name)
    stmt.compile()
    cursor = conn.execute(stmt)
    records = cursor.fetchall()

    cursor.close()

    return records


def select_count_songs_by_album_uuid(conn, album_uuid):
    """select spotify song artist relation by album uuid"""
    stmt = select(
        dbms.spotify_song_artist_relation.c.song_relation_uuid).join(
        dbms.subsonic_spotify_relation,
        dbms.subsonic_spotify_relation.c.spotify_song_uuid == dbms.spotify_song.c.uuid).join(
            dbms.spotify_album,
            dbms.spotify_song.c.album_uuid == dbms.spotify_album.c.uuid).join(
                dbms.spotify_song_artist_relation,
                dbms.spotify_song.c.uuid == dbms.spotify_song_artist_relation.c.song_relation_uuid).join(
                    dbms.spotify_artist,
                    dbms.spotify_artist.c.uuid == dbms.spotify_song_artist_relation.c.artist_relation_uuid).join(
                        dbms.playlist_info,
                        dbms.playlist_info.c.uuid == dbms.subsonic_spotify_relation.c.playlist_info_uuid).where(
        dbms.spotify_song.c.album_uuid == album_uuid)

    stmt = stmt.group_by(
        dbms.subsonic_spotify_relation.c.spotify_song_uuid,
        dbms.playlist_info.c.subsonic_playlist_name)

    stmt.compile()

    stmt = select(func.count()).select_from(stmt.subquery())
    count = conn.execute(stmt).scalar()
    conn.close()

    return count


def select_all_playlists(
        conn_ext=None,
        page=None,
        limit=None,
        order=None,
        asc=None,
        user_id=None):
    """select playlists from database"""
    records = []
    stmt = None
    with conn_ext if conn_ext is not None else dbms.db_engine.connect() as conn:
        stmt = select(
            dbms.playlist_info.c.subsonic_playlist_id,
            dbms.playlist_info.c.subsonic_playlist_name,
            dbms.playlist_info.c.uuid,
            dbms.playlist_info.c.spotify_playlist_uri,
            dbms.playlist_info.c.type,
            dbms.playlist_info.c.ignored,
            dbms.playlist_info.c.import_arg)

        stmt = limit_and_order_stmt(
            stmt, page=page, limit=limit, order=order, asc=asc)

        stmt = _filter_by_owner(stmt, user_id)

        stmt = stmt.group_by(
            dbms.playlist_info.c.subsonic_playlist_name)

        stmt.compile()
        cursor = conn.execute(stmt)
        rows = cursor.fetchall()
        for row in rows:
            total, matched, missing = get_playlist_counts(conn, row.uuid)
            record = {}
            record["uuid"] = row.uuid
            record["subsonic_playlist_id"] = row.subsonic_playlist_id
            record["subsonic_playlist_name"] = row.subsonic_playlist_name
            record["ignored_info"] = row.ignored
            record["import_arg"] = row.import_arg
            record["type"] = row.type
            record["type_desc"] = string.capwords(row.type.replace("_", " "))
            record["spotify_playlist_link"] = "" if row.spotify_playlist_uri is None else str(
                row.spotify_playlist_uri).replace(":", "/").replace("spotify", "https://open.spotify.com")
            record["spotify_playlist_uri"] = "" if row.spotify_playlist_uri is None else row.spotify_playlist_uri
            record["total"] = total
            record["matched"] = matched
            record["missing"] = missing
            record["percentage"] = int(
                (matched / total) * 100) if total != 0 else 0

            records.append(record)

        cursor.close()

        count = count_playlists(conn, user_id=user_id)
        if conn_ext is None:
            conn.close()

    return records, count


def count_playlists(conn, user_id=None):
    """select playlists from database"""
    stmt = select(dbms.playlist_info.c.uuid)
    stmt = _filter_by_owner(stmt, user_id)
    stmt = stmt.group_by(dbms.playlist_info.c.subsonic_playlist_name)
    stmt.compile()
    count = conn.execute(
        select(func.count()).select_from(stmt.subquery())).scalar()

    return count


def get_playlist_counts(conn, pl_info_uuid):
    """select count songs from database"""
    total = count_songs(
        conn,
        missing_only=False,
        search=None,
        song_uuid=None,
        subsonic_song_id=None,
        playlist_uuid=pl_info_uuid,
        is_outer=False)

    missing = count_songs(
        conn,
        missing_only=True,
        search=None,
        song_uuid=None,
        subsonic_song_id=None,
        playlist_uuid=pl_info_uuid,
        is_outer=False)

    matched = total - missing

    return total, matched, missing


def update_ignored_song(uuid, value):
    with dbms.db_engine.connect() as conn:
        stmt = update(
            dbms.spotify_song).where(
            dbms.spotify_song.c.uuid == uuid).values(
            ignored=value)
        stmt.compile()
        conn.execute(stmt)
        conn.commit()
        conn.close()


def update_ignored_artist(uuid, value):
    with dbms.db_engine.connect() as conn:
        stmt = update(
            dbms.spotify_artist).where(
            dbms.spotify_artist.c.uuid == uuid).values(
            ignored=value)

        stmt.compile()
        conn.execute(stmt)
        conn.commit()
        conn.close()


def update_ignored_album(uuid, value):
    with dbms.db_engine.connect() as conn:
        stmt = update(
            dbms.spotify_album).where(
            dbms.spotify_album.c.uuid == uuid).values(
            ignored=value)

        stmt.compile()
        conn.execute(stmt)
        conn.commit()
        conn.close()


def update_ignored_song_pl(uuid, value):
    with dbms.db_engine.connect() as conn:
        stmt = update(
            dbms.subsonic_spotify_relation).where(
            dbms.subsonic_spotify_relation.c.uuid == uuid).values(
            ignored=value)

        stmt.compile()
        conn.execute(stmt)
        conn.commit()
        conn.close()


def update_ignored_playlist(uuid, value):
    with dbms.db_engine.connect() as conn:
        stmt = update(
            dbms.playlist_info).where(
            dbms.playlist_info.c.uuid == uuid).values(
            ignored=value)

        stmt.compile()
        conn.execute(stmt)
        conn.commit()
        conn.close()


dbms = Database(SQLITE, dbname=Config.SQLALCHEMY_DATABASE_NAME)
create_db_tables()
