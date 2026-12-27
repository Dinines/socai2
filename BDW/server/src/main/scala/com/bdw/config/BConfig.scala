package com.bdw.config

object BConfig {
  val pgUrl: String = ConfigUtil.getString("pg.jdbc.url")
  val pgSchema: String = ConfigUtil.getString("pg.schema")
  val pgUser: String = ConfigUtil.getString("pg.user")
  val pgPassword: String = ConfigUtil.getString("pg.password")
  val pgMaxConnections: Int = ConfigUtil.getInt("pg.max.connections")
  val pgWaitMs: Int = ConfigUtil.getInt("pg.wait.ms")
  val pgConnectMs: Int = ConfigUtil.getInt("pg.connect.ms")
  val redis_addr: String = ConfigUtil.getString("redis.addr")
  val redis_port: Int = ConfigUtil.getInt("redis.port")
  val redis_password: String = ConfigUtil.getString("redis.password")
  val redisDatabase: Int = ConfigUtil.getInt("redis.database")
  val bdw_file_extension: Seq[String] = ConfigUtil.getSeqString("bdw.folder_extension.include")
  val httpPort: Int = ConfigUtil.getInt("bdw.http.port")
  val envRulesPath: String = ConfigUtil.getString("bdw.env.rules")

  require(pgUrl.startsWith("jdbc:postgresql://") &&
    !pgUrl.toLowerCase(java.util.Locale.ROOT).matches(".*[?&](currentschema|password|user)=.*"),
    "Use a PostgreSQL URL and provide schema and credentials separately")
  require(pgSchema.matches("[a-z][a-z0-9_]{0,62}") &&
    !Set("public", "socai2", "information_schema").contains(pgSchema) && !pgSchema.startsWith("pg_"),
    "Supply a dedicated BDW schema")
  require(pgMaxConnections > 0 && pgWaitMs > 0 && pgConnectMs > 0, "Invalid PostgreSQL pool settings")
  require(Seq(httpPort, redis_port).forall(p => p > 0 && p <= 65535),
    "Invalid port settings")
}
