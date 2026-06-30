"""支付 Provider 抽象（US-008，capability: payment）。

可插拔：业务代码只依赖 PaymentProvider 协议；现在 MockProvider，
将来接微信/支付宝只需实现协议 + 注册，无需改订单/钱包逻辑。
"""
from __future__ import annotations

import uuid
from typing import Protocol, runtime_checkable


@runtime_checkable
class PaymentProvider(Protocol):
    """支付通道协议（4 方法）。"""

    name: str

    def create_intent(self, *, order_id: str, amount_rmb: float, currency: str) -> dict:
        """创建支付意图，返回 {intent_id, ...}。"""
        ...

    def verify_callback(self, payload: dict) -> bool:
        """校验回调真伪 + 是否支付成功。"""
        ...

    def query(self, intent_id: str) -> str:
        """主动查询支付状态。"""
        ...

    def refund(self, intent_id: str, amount_rmb: float) -> bool:
        """退款。"""
        ...


class MockProvider:
    """Mock 支付：默认必成功，可由回调 payload.success 控制成败（测试/演示）。"""

    name = "mock"

    def create_intent(self, *, order_id: str, amount_rmb: float, currency: str) -> dict:
        return {"intent_id": "mock_" + uuid.uuid4().hex[:16], "provider": "mock", "order_id": order_id}

    def verify_callback(self, payload: dict) -> bool:
        return bool(payload.get("success", True))

    def query(self, intent_id: str) -> str:
        return "pending"

    def refund(self, intent_id: str, amount_rmb: float) -> bool:
        return True


class _UnimplementedProvider:
    """真网关骨架：接入时实现协议 4 方法。"""

    name = "unimplemented"

    def create_intent(self, *, order_id: str, amount_rmb: float, currency: str) -> dict:
        raise NotImplementedError(f"{self.name} 支付 Provider 待接入（TODO：对接商户号/证书/回调验签）")

    def verify_callback(self, payload: dict) -> bool:
        raise NotImplementedError(f"{self.name} 支付 Provider 待接入")

    def query(self, intent_id: str) -> str:
        raise NotImplementedError(f"{self.name} 支付 Provider 待接入")

    def refund(self, intent_id: str, amount_rmb: float) -> bool:
        raise NotImplementedError(f"{self.name} 支付 Provider 待接入")


class WeChatProvider(_UnimplementedProvider):
    name = "wechat"


class AlipayProvider(_UnimplementedProvider):
    name = "alipay"


_PROVIDERS: dict[str, PaymentProvider] = {
    "mock": MockProvider(),
    "wechat": WeChatProvider(),
    "alipay": AlipayProvider(),
}


def get_provider(name: str) -> PaymentProvider:
    provider = _PROVIDERS.get(name)
    if provider is None:
        raise ValueError(f"未知支付通道：{name}")
    return provider
