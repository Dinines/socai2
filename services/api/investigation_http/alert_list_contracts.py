"""Optional HTTP parameters shared by the alert listing and CSV download."""
from typing import Annotated

from fastapi import Query

AlertSourceFilter = Annotated[str | None, Query(
    max_length=512, description="精确匹配 connector_type，仅为 null 时取 source_namespace。首尾空白忽略，留空不限。")]
AlertAssetFilter = Annotated[str | None, Query(
    max_length=512, description="匹配当前材料主机名或 IP，也可用同租户关联资产名称、FQDN 或 IP。名称忽略大小写，IP 按文本精确匹配。首尾空白忽略，留空不限。")]
AlertEventTypeFilter = Annotated[str | None, Query(
    max_length=512, description="精确匹配告警 category。首尾空白忽略，留空不限。")]
