"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import cross_module, reply, resource

# reply 含 /api/reply 固定前缀，先于 resource 的 /api/{module} 动态路由注册。
ROUTERS = [cross_module, reply, resource]
