# Lesson: How `TenantRepository` works

**Files covered**

- `fastapi_backend/app/modules/tenants/repository.py`, the repository itself
- `fastapi_backend/app/api/deps.py`, where its session comes from
- `fastapi_backend/app/modules/tenants/models.py`, which tells SQLAlchemy the table

## The short version

- A **repository** is a class that holds the database code for one kind of thing, here tenants.
- The **session** is SQLAlchemy's workspace for one request. It tracks your objects and turns changes to them into SQL.
- `session.add(tenant)` knows the table because `tenant` is a `Tenant` object, and the `Tenant` class says `__tablename__ = "tenants"`.
- `add()` only queues the object. `flush()` sends the `INSERT`. `commit()` makes it permanent.

## 1. The code, line by line

```python
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Tenant


class TenantRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, tenant: Tenant) -> Tenant:
        self.session.add(tenant)

        await self.session.flush()

        return tenant

    async def get(self, tenant_id: uuid.UUID) -> Tenant | None:
        return await self.session.get(Tenant, tenant_id)
```

### Imports

| Line | Why it is there |
| --- | --- |
| `import uuid` | Python's built-in UUID module, used for the type of `tenant_id` |
| `from sqlalchemy.ext.asyncio import AsyncSession` | The async version of SQLAlchemy's session, used as a type hint |
| `from app.models import Tenant` | The model class, which is linked to the `tenants` table |

### The constructor

```python
class TenantRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
```

- `__init__` runs when you write `TenantRepository(session)`. It is Python's `constructor`.
- `self` is the object being created, like `this` in TypeScript.
- `session: AsyncSession` means the caller must supply a session. The repository doesn't create one.
- `-> None` says that `__init__` returns nothing.
- `self.session = session` stores the session so the other methods can use it.

### `add`: save a new tenant

```python
async def add(self, tenant: Tenant) -> Tenant:
    self.session.add(tenant)
    await self.session.flush()
    return tenant
```

1. `async def` means the method can pause while waiting for the database, so the server can handle other requests.
2. `self.session.add(tenant)` puts the object on the session's "to be saved" list. **No SQL is sent**, which is why there is no `await`.
3. `await self.session.flush()` sends the pending SQL to Postgres. This talks to the database, so it needs `await`.
4. `return tenant` returns the **same object** you passed in. It now has its `id`, `created_at` and `updated_at`.

The repository's `add` and the session's `add` are different methods that happen to share a name.

### `get`: find a tenant by id

```python
async def get(self, tenant_id: uuid.UUID) -> Tenant | None:
    return await self.session.get(Tenant, tenant_id)
```

- `Tenant | None` means it returns a tenant, or `None` if no row has that id. The service turns `None` into a `NotFoundError`.
- `session.get(Tenant, tenant_id)` means "find the `Tenant` with this primary key". You pass the **class** because an id alone doesn't say which table to search.
- If this session has already loaded that tenant, it normally returns the same object without another query.

## 2. What is the session?

Think of a shopping cart. You put things in it, and nothing is final until you check out.

A session does three jobs:

1. **Tracks objects.** It remembers what you added, loaded and changed.
2. **Writes the SQL.** It works out which `INSERT`, `UPDATE` or `DELETE` statements are needed.
3. **Manages a transaction.** Everything in it is saved together or not at all.

A session is **not** the database connection. It borrows a connection from the engine's pool when it first needs one, and returns it when the transaction ends.

| Object | Lifetime | Job |
| --- | --- | --- |
| Engine | One for the whole app | Owns the pool of connections |
| Sessionmaker | One for the whole app | Creates sessions |
| Session | One per request | Tracks that request's objects and transaction |

It is also unrelated to a login session or a browser session.

### Where it comes from

`get_session` in `deps.py` creates it:

```python
async with sessionmaker() as session:
    try:
        yield session            # your route runs here
        await session.commit()   # the route succeeded: save everything
    except Exception:
        await session.rollback() # the route failed: undo everything
        raise
```

It then gets passed down:

```text
get_session ──> get_tenant_service ──> TenantRepository(session) ──> self.session
```

## 3. How does `session.add` know the table?

The object carries that information through its **class**. It takes two steps.

**Step 1: when the app starts, SQLAlchemy learns about the class.**

```python
class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tenants"
    name: Mapped[str] = mapped_column(String(100))
```

Because `Tenant` inherits from `Base`, SQLAlchemy inspects it as soon as Python defines it. It builds a **mapping** between the class and the table:

```text
Tenant             ->  table  tenants
Tenant.id          ->  column tenants.id
Tenant.name        ->  column tenants.name
Tenant.created_at  ->  column tenants.created_at
Tenant.updated_at  ->  column tenants.updated_at
```

**Step 2: when you save, SQLAlchemy looks up that mapping.**

```text
session.add(tenant)
  type(tenant) is Tenant          "what class is this?"
  Tenant is mapped to "tenants"   "which table?"

session.flush()
  read tenant.name, generate the id
  INSERT INTO tenants (id, name) ...
```

So `session.add(User(...))` goes to the `users` table through the same method, because `User` has `__tablename__ = "users"`.

You can look at the mapping yourself:

```python
Tenant.__table__.name   # 'tenants'
```

An object without a mapping is rejected:

```python
session.add({"name": "Acme"})
# UnmappedInstanceError: Class 'builtins.dict' is not mapped
```

### Why does it insert instead of update?

The session also tracks whether an object is new:

- You created it with `Tenant(name="Acme")` and added it: it is new, so the session sends an `INSERT`.
- You loaded it with `session.get(...)` and changed it: the row exists, so the session sends an `UPDATE`.

That means an update needs no `add()` at all:

```python
tenant = await session.get(Tenant, tenant_id)
tenant.name = "New name"   # the session notices this change
await session.flush()      # UPDATE tenants SET name=..., updated_at=now() WHERE ...
```

## 4. `add`, `flush` and `commit`

| Step | SQL sent? | `tenant.id` | Visible to other requests? |
| --- | --- | --- | --- |
| `Tenant(name="Acme")` | No | `None` | No |
| `session.add(tenant)` | No | `None` | No |
| `await session.flush()` | `INSERT` | Has a value | No |
| `await session.commit()` | `COMMIT` | Has a value | Yes |

The `INSERT` sent to Postgres looks like this:

```sql
INSERT INTO tenants (id, name)
VALUES ($1::UUID, $2::VARCHAR)
RETURNING tenants.created_at, tenants.updated_at
```

- SQLAlchemy generates `id` in Python during the flush.
- Postgres generates the two timestamps. `RETURNING` sends them back, and SQLAlchemy puts them on your object.

**Why flush here?** The router builds `TenantRead` straight after, and that needs `id` and `created_at`. Without the flush, both would still be `None` and the request would fail with a 500.

**Why not commit here?** A later step in the same request might fail. Suppose a request creates a tenant and then its first admin user. If the user fails, the tenant should be undone too. Leaving the commit to `get_session` makes that work.

## 5. A full request

`POST /tenants` with `{"name": "Acme"}`:

```text
1. get_session     creates a session
2. router          calls service.create(data)
3. service         builds Tenant(name="Acme")
4. repository      session.add(tenant)      queued
                   session.flush()          BEGIN, INSERT ... RETURNING
5. router          builds TenantRead from the tenant
6. get_session     session.commit()         COMMIT
7. FastAPI         sends the 201 response
```

`database_echo` is on by default in `config.py`, so you can watch this SQL in your server log.

## 6. The TypeScript equivalent

### Closest match: MikroORM

MikroORM works the same way as SQLAlchemy: it tracks objects and writes them on `flush`. These examples use version 6; decorator imports differ in version 7.

```typescript
// tenant.entity.ts
import { randomUUID } from "node:crypto";
import { Entity, OptionalProps, PrimaryKey, Property } from "@mikro-orm/core";

@Entity({ tableName: "tenants" }) // like __tablename__
export class Tenant {
  // Tells TypeScript these can be left out when creating a tenant.
  [OptionalProps]?: "createdAt" | "updatedAt";

  @PrimaryKey({ type: "uuid" })
  id: string = randomUUID();

  @Property({ type: "string", length: 100 })
  name: string;

  @Property({ type: "Date", columnType: "timestamptz", defaultRaw: "now()" })
  createdAt!: Date;

  @Property({
    type: "Date",
    columnType: "timestamptz",
    defaultRaw: "now()",
    onUpdate: () => new Date(),
  })
  updatedAt!: Date;

  constructor(name: string) {
    this.name = name;
  }
}
```

```typescript
// tenant.repository.ts
import type { EntityManager } from "@mikro-orm/postgresql";
import { Tenant } from "./tenant.entity";

export class TenantRepository {
  constructor(private readonly em: EntityManager) {}

  async add(tenant: Tenant): Promise<Tenant> {
    this.em.persist(tenant); // queue it, no SQL yet
    await this.em.flush(); // send the INSERT
    return tenant;
  }

  async get(tenantId: string): Promise<Tenant | null> {
    return this.em.findOne(Tenant, { id: tenantId });
  }
}
```

| Python (SQLAlchemy) | TypeScript (MikroORM) |
| --- | --- |
| `AsyncSession` | `EntityManager` |
| `session.add(tenant)` | `em.persist(tenant)` |
| `await session.flush()` | `await em.flush()` |
| `await session.get(Tenant, id)` | `await em.findOne(Tenant, { id })` |
| `__tablename__ = "tenants"` | `@Entity({ tableName: "tenants" })` |
| `self.session = session` | `private readonly em` in the constructor |
| `Tenant \| None` | `Tenant \| null` |

Two differences to know:

- **`flush()` can commit.** Outside a transaction, MikroORM's `flush()` opens one and commits it. To get Folio's behaviour, wrap the request in a transaction and pass its `em` to the repository:

  ```typescript
  await orm.em.fork().transactional(async (em) => {
    const service = new TenantService(new TenantRepository(em));
    return service.create({ name: "Acme" });
  }); // commits here, or rolls back if something threw
  ```

- **The id exists earlier.** In this version, `randomUUID()` runs when the object is created. In Folio, the id is generated during the flush.

### The other common style: Drizzle

Drizzle doesn't track objects. You **name the table in every query**, so there is nothing to look up and nothing to flush.

```typescript
import { randomUUID } from "node:crypto";
import { eq } from "drizzle-orm";
import type { NodePgDatabase } from "drizzle-orm/node-postgres";
import { pgTable, timestamp, uuid, varchar } from "drizzle-orm/pg-core";

export const tenants = pgTable("tenants", {
  id: uuid("id").primaryKey().$defaultFn(() => randomUUID()),
  name: varchar("name", { length: 100 }).notNull(),
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp("updated_at", { withTimezone: true })
    .notNull()
    .defaultNow()
    .$onUpdate(() => new Date()),
});

type Tenant = typeof tenants.$inferSelect;
type NewTenant = typeof tenants.$inferInsert;

export class TenantRepository {
  constructor(private readonly db: NodePgDatabase) {}

  async add(data: NewTenant): Promise<Tenant> {
    const [tenant] = await this.db.insert(tenants).values(data).returning();
    if (!tenant) throw new Error("insert returned no row");
    return tenant;
  }

  async get(tenantId: string): Promise<Tenant | null> {
    const [tenant] = await this.db.select().from(tenants).where(eq(tenants.id, tenantId));
    return tenant ?? null;
  }
}
```

Here `insert(tenants)` answers "which table?" directly. In SQLAlchemy, the object's class answers it.

## 7. Common mistakes

1. **Writing `await session.add(tenant)`.** `add` is not async and returns `None`, so this raises a `TypeError`.
2. **Forgetting `await` on `flush()` or `get()`.** The code doesn't run. You get a coroutine object, similar to an unhandled Promise in TypeScript, except that a Promise would have started.
3. **Calling `commit()` in a repository.** Later steps in the request can no longer undo that work.
4. **Sharing one session between requests or concurrent tasks.** A session handles one task at a time. For example, don't run two queries on the same session with `asyncio.gather`.

## Check yourself

1. How does `session.add(user)` know to use `users` and not `tenants`?
2. After `flush()` but before `commit()`, the server crashes. Is the tenant saved?
3. Why does `session.get` take `Tenant` as an argument when `session.add` doesn't?

<details>
<summary>Answers</summary>

1. `user` is a `User` object, and the `User` class is mapped to `users` through `__tablename__`.
2. No. The `INSERT` was part of a transaction that never committed, so Postgres discards it.
3. `add` receives an object, and its class identifies the table. `get` receives only an id, so you must say which class to look for.

</details>
