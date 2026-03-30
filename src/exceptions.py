"""流水线异常。"""


class PipelineCancelled(Exception):
    """用户主动中断分析。"""
