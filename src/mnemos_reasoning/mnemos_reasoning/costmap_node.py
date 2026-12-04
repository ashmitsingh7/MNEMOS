"""ROS 2 node demonstrating the bounded MNEMOS costmap adapter contract.

This node consumes `/mnemos/memory_cost_bias` and maintains an in-memory
cost patch ledger. It does NOT modify any Nav2 costmap; a real integration
would implement CostmapAdapter against the Nav2 costmap API.
"""
from __future__ import annotations

import json
from math import isfinite
from time import monotonic

import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32, String

from .costmap_adapter import InMemoryCostmapAdapter, CostPatch


class MnemosCostmapNode(Node):
    def __init__(self) -> None:
        super().__init__("mnemos_costmap_adapter")
        self.declare_parameter("maximum_absolute_bias", 0.35)
        self.declare_parameter("advice_timeout_seconds", 2.0)
        self.declare_parameter("safety_poll_seconds", 0.25)
        self.adapter = InMemoryCostmapAdapter(
            self.get_parameter("maximum_absolute_bias").value)
        self.advice_timeout = float(self.get_parameter("advice_timeout_seconds").value)
        poll_seconds = float(self.get_parameter("safety_poll_seconds").value)
        if not isfinite(self.advice_timeout) or self.advice_timeout <= 0.0:
            raise ValueError("advice_timeout_seconds must be finite and positive")
        if not isfinite(poll_seconds) or poll_seconds <= 0.0:
            raise ValueError("safety_poll_seconds must be finite and positive")
        self.last_advice_at: float | None = None
        self.create_subscription(Float32, "/mnemos/memory_cost_bias", self._bias, 10)
        self.create_subscription(String, "/mnemos/memory_advice", self._advice, 10)
        self.create_timer(poll_seconds, self._expire_advice)
        self.get_logger().info("MNEMOS advisory ledger started (no Nav2 costmap writes).")

    def _bias(self, message: Float32) -> None:
        if not isfinite(message.data):
            self.adapter.clear()
            self.last_advice_at = None
            self.get_logger().warn("Non-finite memory bias; cleared advisory ledger.")
            return
        self.get_logger().debug(f"Received memory bias: {message.data:.3f}")
        if message.data == 0.0:
            self.adapter.clear()
            self.last_advice_at = None

    def _advice(self, message: String) -> None:
        try:
            payload = json.loads(message.data)
            if payload.get("action") == "abstain":
                self.adapter.clear()
                self.last_advice_at = None
                return
            episode_id = payload.get("episode_id")
            bias = float(payload.get("cost_bias", 0.0))
            explanation = payload.get("explanation", [])
            if not isinstance(episode_id, str) or not episode_id:
                raise ValueError("episode_id must be a non-empty string")
            if not isfinite(bias):
                raise ValueError("cost_bias must be finite")
            if not isinstance(explanation, list) or not all(
                    isinstance(item, str) for item in explanation):
                raise ValueError("explanation must be a list of strings")
        except (json.JSONDecodeError, AttributeError, TypeError, ValueError):
            self.get_logger().warn("Invalid advice payload; ignored.")
            return
        patch = CostPatch(cost_bias=bias, episode_id=episode_id,
                          explanation=tuple(explanation))
        try:
            self.adapter.apply(patch)
        except ValueError as exc:
            self.adapter.clear()
            self.last_advice_at = None
            self.get_logger().warn(str(exc))
            return
        self.last_advice_at = monotonic() if bias != 0.0 else None

    def _expire_advice(self) -> None:
        if (self.last_advice_at is not None and
                monotonic() - self.last_advice_at > self.advice_timeout):
            self.adapter.clear()
            self.last_advice_at = None
            self.get_logger().debug("Memory advice expired; cleared advisory ledger.")


def main() -> None:
    rclpy.init()
    node = MnemosCostmapNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
