import hashlib
import hmac
import os
import sqlite3
from typing import List, Dict, Any, Optional


class InstagramBackend:
    def __init__(self, db_path: str = "instagram.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row  # Return rows as dictionary-like objects
        self.conn.execute("PRAGMA foreign_keys = ON;")

    def init_db(self, schema_sql: str) -> None:
        """Initialize database tables from SQL schema."""
        self.conn.executescript(schema_sql)
        self.conn.commit()

    # -------------------------
    # Security & Auth Helpers
    # -------------------------
    @staticmethod
    def hash_password(password: str) -> str:
        """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
        salt = os.urandom(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
        return f"{salt.hex()}:{dk.hex()}"

    @staticmethod
    def verify_password(password: str, stored_hash: str) -> bool:
        """Verify a plaintext password against a stored salt:hash string."""
        salt_hex, hash_hex = stored_hash.split(":")
        salt = bytes.fromhex(salt_hex)
        expected_dk = bytes.fromhex(hash_hex)
        actual_dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
        return hmac.compare_digest(actual_dk, expected_dk)

    # -------------------------
    # User Management
    # -------------------------
    def register_user(self, username: str, email: str, password: str, bio: str = "") -> int:
        """Register a new user and return their user ID."""
        password_hash = self.hash_password(password)
        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT INTO users (username, email, password_hash, bio)
            VALUES (?, ?, ?, ?)
            """,
            (username, email, password_hash, bio),
        )
        self.conn.commit()
        return cursor.lastrowid

    def login_user(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        """Authenticate a user and return user info if valid, else None."""
        row = self.conn.execute(
            "SELECT id, username, email, password_hash, bio FROM users WHERE username = ?",
            (username,),
        ).fetchone()

        if row and self.verify_password(password, row["password_hash"]):
            return {
                "id": row["id"],
                "username": row["username"],
                "email": row["email"],
                "bio": row["bio"],
            }
        return None

    # -------------------------
    # Posts & Feed
    # -------------------------
    def create_post(self, user_id: int, image_url: str, caption: str = "") -> int:
        """Create a new post and return its post ID."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT INTO posts (user_id, image_url, caption)
            VALUES (?, ?, ?)
            """,
            (user_id, image_url, caption),
        )
        self.conn.commit()
        return cursor.lastrowid

    def get_user_feed(self, user_id: int, limit: int = 20, offset: int = 0) -> List[Dict[str, Any]]:
        """
        Retrieve posts from users that `user_id` follows, ordered newest first.
        Includes author username, like count, and comment count.
        """
        rows = self.conn.execute(
            """
            SELECT
                p.id,
                p.user_id,
                u.username AS author_username,
                p.image_url,
                p.caption,
                p.created_at,
                (SELECT COUNT(*) FROM likes l WHERE l.post_id = p.id) AS like_count,
                (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
            FROM posts p
            JOIN users u ON p.user_id = u.id
            JOIN followers f ON p.user_id = f.following_id
            WHERE f.follower_id = ?
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT ? OFFSET ?
            """,
            (user_id, limit, offset),
        ).fetchall()

        return [dict(row) for row in rows]

    # -------------------------
    # Social Interactions
    # -------------------------
    def follow_user(self, follower_id: int, following_id: int) -> bool:
        """Follow a user. Returns True if newly followed, False if already following."""
        try:
            self.conn.execute(
                """
                INSERT INTO followers (follower_id, following_id)
                VALUES (?, ?)
                """,
                (follower_id, following_id),
            )
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            # Raised if already following or if follower_id == following_id
            return False

    def like_post(self, user_id: int, post_id: int) -> bool:
        """Like a post. Returns True if newly liked, False if already liked."""
        try:
            self.conn.execute(
                """
                INSERT INTO likes (post_id, user_id)
                VALUES (?, ?)
                """,
                (post_id, user_id),
            )
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def add_comment(self, user_id: int, post_id: int, content: str) -> int:
        """Add a comment to a post and return the comment ID."""
        if not content.strip():
            raise ValueError("Comment content cannot be empty.")

        cursor = self.conn.cursor()
        cursor.execute(
            """
            INSERT INTO comments (post_id, user_id, content)
            VALUES (?, ?, ?)
            """,
            (post_id, user_id, content),
        )
        self.conn.commit()
        return cursor.lastrowid

    def get_post_comments(self, post_id: int) -> List[Dict[str, Any]]:
        """Fetch all comments for a given post."""
        rows = self.conn.execute(
            """
            SELECT c.id, c.content, c.created_at, u.username
            FROM comments c
            JOIN users u ON c.user_id = u.id
            WHERE c.post_id = ?
            ORDER BY c.created_at ASC
            """,
            (post_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        self.conn.close()


# -------------------------
# Example Usage
# -------------------------
if __name__ == "__main__":
    SCHEMA = """
    PRAGMA foreign_keys = ON;
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        bio TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        image_url TEXT NOT NULL,
        caption TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS followers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        follower_id INTEGER NOT NULL,
        following_id INTEGER NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (follower_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (following_id) REFERENCES users(id) ON DELETE CASCADE,
        UNIQUE (follower_id, following_id),
        CHECK (follower_id != following_id)
    );
    CREATE TABLE IF NOT EXISTS likes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        UNIQUE (post_id, user_id)
    );
    CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        content TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """

    app = InstagramBackend(":memory:")
    app.init_db(SCHEMA)

    # 1. Register users
    alice_id = app.register_user("alice", "alice@example.com", "secret123", "Photographer")
    bob_id = app.register_user("bob", "bob@example.com", "hunter2", "Coffee lover")

    # 2. Bob follows Alice
    app.follow_user(follower_id=bob_id, following_id=alice_id)

    # 3. Alice creates a post
    post_id = app.create_post(alice_id, "https://cdn.example.com/sunset.jpg", "Evening sunset!")

    # 4. Bob likes and comments on Alice's post
    app.like_post(user_id=bob_id, post_id=post_id)
    app.add_comment(user_id=bob_id, post_id=post_id, content="Amazing shot!")

    # 5. Retrieve Bob's feed
    bobs_feed = app.get_user_feed(user_id=bob_id)
    print("Bob's Feed:", bobs_feed)
    print("Post Comments:", app.get_post_comments(post_id))

    app.close()
                                    app=InstagramBackend()
 def app(environ, start_response):
start_response('200 OK', [('Content-Type', 'text/plain')])
return [b'Instagram Backend Running']