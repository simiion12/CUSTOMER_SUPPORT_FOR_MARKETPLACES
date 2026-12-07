import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import chain
from typing import Annotated, ClassVar, Self
from uuid import UUID

from fastapi import Depends, Query
from pydantic import BaseModel, StringConstraints, computed_field
from sqlalchemy import ColumnElement, Select, String, cast, func, literal, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import SearchRefKind
from src.core.exceptions import SearchRefNotAcceptedError
from src.models import Product

UUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"

SEARCH_REF_IDS: dict[SearchRefKind, tuple[str, Callable[[str], int | UUID]]] = {
    SearchRefKind.CONVERSATION: (r"\d+", int),
    SearchRefKind.ORDER: (UUID_PATTERN, UUID),
    SearchRefKind.PRODUCT: (UUID_PATTERN, UUID),
    SearchRefKind.CALL_LIST: (UUID_PATTERN, UUID),
    SearchRefKind.AGENT: (UUID_PATTERN, UUID),
}

SearchRef = Annotated[
    str,
    StringConstraints(
        pattern=f"^({'|'.join(f'{kind}:(?:{pattern})' for kind, (pattern, _) in SEARCH_REF_IDS.items())})$"
    ),
]

SEARCH_REFS_LIMIT = 100


class SearchPage[T](BaseModel):
    items: list[T]
    has_more: bool
    total: int | None = None


@dataclass(frozen=True)
class Search:
    q: str = ""
    limit: int = 20
    offset: int = 0
    picked: dict[SearchRefKind, list[int | UUID]] | None = None

    @classmethod
    def from_query(
        cls,
        q: str = Query("", max_length=100),
        limit: int = Query(20, ge=1, le=50),
        offset: int = Query(0, ge=0),
    ) -> Self:
        return cls(q=q.strip(), limit=limit, offset=offset)

    @classmethod
    def from_refs(cls, picked: dict[SearchRefKind, list[int | UUID]]) -> Self:
        """A reloaded page holds only refs, so its chips are redrawn from ids; a kind with no refs matches nothing."""
        return cls(limit=SEARCH_REFS_LIMIT, picked={kind: [] for kind in SearchRefKind} | picked)

    def where(self, stmt: Select, *columns: ColumnElement, extra: Iterable[ColumnElement[bool]] = ()) -> Select:
        if not self.q:
            return stmt
        escaped = re.sub(r"([\\%_])", r"\\\1", self.q)
        pattern = f"%{escaped}%"
        return stmt.where(or_(*(column.ilike(pattern, escape="\\") for column in columns), *extra))

    async def page[T: BaseModel](
        self, db: AsyncSession, stmt: Select, item: type[T], *, total: bool = False
    ) -> SearchPage[T]:
        count = await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) if total else None
        result = await db.execute(stmt.limit(self.limit + 1).offset(self.offset))
        rows = list(result.scalars() if len(stmt.column_descriptions) == 1 else result.mappings())
        items = [item.model_validate(row) for row in rows[: self.limit]]
        return SearchPage(items=items, has_more=len(rows) > self.limit, total=count)

    def ranked(self, stmt: Select, kind: SearchRefKind, *sort_keys: ColumnElement) -> Select:
        """Every column rides in one jsonb payload, so streams of different shapes union into one column list."""
        if self.picked is not None:
            stmt = stmt.where(stmt.selected_columns.id.in_(self.picked[kind]))
        fields = chain.from_iterable((literal(column.key), column) for column in stmt.selected_columns)
        return stmt.with_only_columns(
            func.dense_rank().over(order_by=sort_keys).label("rank"),
            func.jsonb_build_object("kind", kind.value, *fields).label("payload"),
        )

    def products(self, *where: ColumnElement[bool]) -> Select:
        """One product stream for every typeahead, so a product reads the same wherever it is picked."""
        name = func.coalesce(Product.display_name, Product.name)
        stmt = select(
            Product.id,
            name.label("name"),
            Product.part_number.label("sku"),
            Product.pnk,
            cast(Product.emag_id, String).label("external_id"),
            Product.image_url,
        ).where(*where)
        stmt = self.where(stmt, Product.name, Product.display_name, Product.pnk, Product.part_number)
        return self.ranked(stmt, SearchRefKind.PRODUCT, name, Product.id)

    async def mixed[T](self, db: AsyncSession, page: type[SearchPage[T]], *streams: Select) -> SearchPage[T]:
        """One ranked stream in argument order, so the typeahead's single offset never skips or repeats a row."""
        union = union_all(
            *(stream.add_columns(literal(position).label("position")) for position, stream in enumerate(streams))
        )
        ranked = union.selected_columns
        query = union.order_by(ranked.position, ranked.rank).offset(self.offset).limit(self.limit + 1)
        payloads = [row.payload for row in (await db.execute(query)).all()]
        return page(items=payloads[: self.limit], has_more=len(payloads) > self.limit)


class SearchRefMixin[T](BaseModel):
    REF_KIND: ClassVar[SearchRefKind]
    id: T

    @computed_field
    @property
    def ref(self) -> str:
        return f"{self.REF_KIND}:{self.id}"


def split_search_refs(refs: list[str], kinds: frozenset[SearchRefKind]) -> dict[SearchRefKind, list[int | UUID]]:
    """A kind the view does not name fails loud, so a pick sent to the wrong view never reads as unfiltered."""
    ids: dict[SearchRefKind, list[int | UUID]] = {kind: [] for kind in kinds}
    for ref in refs:
        kind, _, value = ref.partition(":")
        if kind not in kinds:
            raise SearchRefNotAcceptedError(f"search_ids: '{kind}' not accepted here, use {', '.join(sorted(kinds))}")
        _, parse = SEARCH_REF_IDS[SearchRefKind(kind)]
        ids[SearchRefKind(kind)].append(parse(value))
    return ids


class SearchRefs:
    def __init__(self, *kinds: SearchRefKind):
        self.kinds = frozenset(kinds)

    def __call__(
        self,
        search_ids: list[SearchRef] = Query(None, max_length=SEARCH_REFS_LIMIT),
    ) -> dict[SearchRefKind, list[int | UUID]]:
        return split_search_refs(search_ids or [], self.kinds)


SearchQuery = Annotated[Search, Depends(Search.from_query)]
