"""SQLite 会话与短事务封装：开启 WAL 模式，确保大模型网络请求期间不持有数据库锁。"""
from contextlib import contextmanager
import sqlite3
from app.db.models import SCHEMA

class Database:
    """轻量级 SQLite 数据访问类，提供连接创建、初始化、短事务与便捷查询方法。"""
    def __init__(self, path):
        """保存数据库文件路径。"""
        self.path = path  # SQLite 数据库文件路径

    def connect(self):
        """创建配置好外键约束、行字典映射和忙等待超时的数据库连接。"""
        db = sqlite3.connect(self.path, timeout=15, check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=15000")
        return db

    def initialize(self):
        """启用 WAL 日志模式，执行建表脚本并对已有旧库做向后兼容列迁移。"""
        db = self.connect()
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            cols = {row["name"] for row in db.execute("PRAGMA table_info(messages)").fetchall()}
            if "agent_id" not in cols:
                db.execute("ALTER TABLE messages ADD COLUMN agent_id TEXT")
            if "agent_name" not in cols:
                db.execute("ALTER TABLE messages ADD COLUMN agent_name TEXT")
            db.commit()
        finally:
            db.close()

    @contextmanager
    def transaction(self):
        """提供 BEGIN IMMEDIATE 写事务上下文管理器，异常时自动回滚并关闭连接。"""
        db = self.connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def all(self, sql, args=()):
        """执行只读查询并将全部结果行转换为字典列表返回。"""
        db = self.connect()
        try:
            return [dict(row) for row in db.execute(sql, args).fetchall()]
        finally:
            db.close()

    def one(self, sql, args=()):
        """执行只读查询并返回首行字典，无结果时返回 None。"""
        rows = self.all(sql, args)
        return rows[0] if rows else None
