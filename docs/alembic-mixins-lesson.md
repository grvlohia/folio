# Lesson: Mixins in Folio's database models

**Files covered**

- `fastapi_backend/app/core/db.py`, where the mixins are defined
- `fastapi_backend/app/modules/tenants/models.py`, where they are used

## The short version

Most tables in an app need the same few columns: an `id`, a `created_at` and an `updated_at`. Instead of retyping them for every table, we write them once in small classes called **mixins**. A table then gets those columns by listing the mixins in its definition.

`Tenant` declares only one column itself (`name`), but its table has four. The mixins supply the other three.

## 1. Background you need first

### A class is a blueprint

```python
class Dog:
    legs = 4
```

`Dog` is a blueprint. `Dog()` creates an actual dog from it, called an **instance**.

### Inheritance: getting things from another class

Names in the parentheses after a class name are its **parents**. The class receives everything they define.

```python
class Animal:
    alive = True

class Dog(Animal):
    legs = 4

Dog.alive   # True, inherited from Animal
```

Python allows several parents at once: `class Dog(Animal, Pet)`. Mixins rely on this.

### A mixin is a small parent class that adds one feature

A mixin isn't meant to be used alone. You mix it into other classes, like a topping added to ice cream.

"Mixin" is not a Python keyword. It is a naming habit: ending a class name in `Mixin` tells readers "combine me with something else".

If you know TypeScript, this is close to `type Tenant = WithId & WithTimestamps & { name: string }`. The difference is that Python mixins also carry real behaviour, not only types.

### SQLAlchemy: Python classes that describe database tables

FastAPI handles web requests; it is not involved in these two files. They use **SQLAlchemy**, a library that maps Python to a database:

| Python | Database |
| --- | --- |
| A class (`Tenant`) | A table (`tenants`) |
| An attribute (`name`) | A column (`name`) |
| An instance (`Tenant(name="Acme")`) | A row |

A class that describes a table is called a **model**. A column looks like this:

```python
name: Mapped[str] = mapped_column(String(100))
```

- `name` is the column name.
- `Mapped[str]` says the value is text when you use it in Python.
- `mapped_column(String(100))` holds the database details: text, 100 characters at most.

## 2. The problem mixins solve

Without mixins, every model repeats the same columns:

```python
class Tenant(Base):
    __tablename__ = "tenants"
    id: ...           # repeated
    created_at: ...   # repeated
    updated_at: ...   # repeated
    name: ...

class User(Base):
    __tablename__ = "users"
    id: ...           # repeated
    created_at: ...   # repeated
    updated_at: ...   # repeated
    email: ...
```

With ten tables, you have ten copies. One will eventually be mistyped, and any change must be made ten times.

## 3. The mixins in `db.py`

### `UUIDPrimaryKeyMixin`: gives a table its `id`

```python
class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4, sort_order=-10)
```

| Piece | Meaning |
| --- | --- |
| `uuid.UUID` | The id is a long random value such as `3f2b8c1e-...`, not 1, 2, 3 |
| `primary_key=True` | This column uniquely identifies each row |
| `default=uuid.uuid4` | If you don't supply an id, Python generates one when the row is saved |
| `sort_order=-10` | Puts `id` first in the table. Lower numbers come first; the default is 0 |

Two details:

- **Why random ids?** With 1, 2, 3, someone who sees `/tenants/5` can guess that `/tenants/6` exists. UUIDs are impractical to guess. You still need permission checks, though.
- **Why `uuid.uuid4` and not `uuid.uuid4()`?** Without parentheses, we hand over the function itself, and SQLAlchemy calls it for each new row. With parentheses, it would run once at startup, and every row would get the same id.

### `TimestampMixin`: records when a row was created and changed

```python
class TimestampMixin:
    __mapper_args__ = {"eager_defaults": True}

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), sort_order=10
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), sort_order=10
    )
```

| Piece | Meaning |
| --- | --- |
| `DateTime(timezone=True)` | A date and time that is timezone-aware |
| `server_default=func.now()` | The **database** fills in the current time when the row is created |
| `onupdate=func.now()` | SQLAlchemy sets a new time when it updates the row. Only `updated_at` has this |
| `sort_order=10` | Puts these columns at the end of the table |

**Note:** `onupdate` is applied by SQLAlchemy, not by the database. If you edit a row by hand with SQL in `psql`, `updated_at` won't change.

**What is `eager_defaults` for?** The database picks the timestamps, so Python doesn't know them until it is told. This setting means "when you save a row, send the generated values straight back". Without it, reading `tenant.updated_at` after an update could trigger a hidden extra database query. Folio's database code is asynchronous, where such hidden queries fail with a `MissingGreenlet` error. Putting the setting in the mixin protects every model that has these timestamps.

### `Base` is not a mixin

```python
class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
```

`Base` is what makes a class a database model. It also keeps the list of all the app's tables, which Alembic (the tool that applies database changes) reads.

The mixins do **not** inherit from `Base`, on purpose. They are not tables, only reusable pieces of one.

## 4. How `Tenant` uses them

```python
class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A workspace. Every tenant-owned row in Folio points at one of these."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(100))
```

Read the first line as: "`Tenant` is a database table (`Base`), with an id (`UUIDPrimaryKeyMixin`) and timestamps (`TimestampMixin`)."

```text
UUIDPrimaryKeyMixin ──> id
Tenant itself ────────> name
TimestampMixin ───────> created_at, updated_at
Base ─────────────────> "this is a database table"
```

This is the SQL that SQLAlchemy generates from the model:

```sql
CREATE TABLE tenants (
    id UUID NOT NULL,                                             -- UUIDPrimaryKeyMixin
    name VARCHAR(100) NOT NULL,                                   -- Tenant
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,   -- TimestampMixin
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,   -- TimestampMixin
    CONSTRAINT pk_tenants PRIMARY KEY (id)
)
```

The `sort_order` values produce this column order. The name `pk_tenants` comes from the naming rules in `Base`.

**Why is `Base` last?** When parents define the same thing, Python uses the leftmost one. Listing mixins first lets them take priority over the general-purpose `Base`.

### What happens when you create one

```python
tenant = Tenant(name="Acme")   # you supply only the name
# tenant.id and tenant.created_at are both None here

session.add(tenant)
await session.commit()         # the row is saved
# tenant.id, tenant.created_at and tenant.updated_at now have values
```

The `None` stage often surprises people: the id is generated when the row is **saved**, not when you create the object.

## 5. How this helps as Folio grows

- **Less to write.** The `User` model in milestone 1 starts with `class User(UUIDPrimaryKeyMixin, TimestampMixin, Base)` and gets the same three columns.
- **Consistency.** Every table that uses the mixins has the same column names and types, so you never wonder whether it is `created_at` or `createdOn`.
- **One place to change.** Edit the mixin and every model using it follows. Existing databases still need an Alembic migration to match.
- **Pick what you need.** Because there are two mixins, a table can take one without the other. A log table whose rows never change might take the id mixin and define only its own `created_at`.

**Why not put these columns in `Base`?** Then every table would be forced to have them. For example, a table that only links users to projects may use the two ids together as its key and need no `id` of its own.

## 6. Common mistakes

1. **Forgetting `Base`.** `class Tenant(UUIDPrimaryKeyMixin, TimestampMixin)` is an ordinary Python class, and no table is created.
2. **Forgetting `UUIDPrimaryKeyMixin`.** SQLAlchemy requires a primary key, so you get an error unless the model defines its own.
3. **Expecting shared data.** Mixins share the column *definition*, not the values. `tenants.id` and `users.id` are separate columns in separate tables.
4. **Redefining `__mapper_args__` in a model.** This replaces the mixin's version, so include `"eager_defaults": True` in yours.

## Check yourself

1. `Tenant` declares one column. Why does its table have four?
2. What would go wrong with `default=uuid.uuid4()`?
3. What is `tenant.id` right after `Tenant(name="Acme")`, before saving?

<details>
<summary>Answers</summary>

1. `UUIDPrimaryKeyMixin` adds `id`, and `TimestampMixin` adds `created_at` and `updated_at`.
2. It would run once at startup, so every row would get the same id, and the second insert would fail because primary keys must be unique.
3. `None`. The id is generated when the row is saved.

</details>
