import postgres from "postgres";

let sql: ReturnType<typeof postgres>;

function getDb() {
  if (!sql) {
    const url = process.env.DATABASE_URL;
    if (!url) throw new Error("DATABASE_URL is not set");
    sql = postgres(url, { max: 10 });
  }
  return sql;
}

export default getDb;
