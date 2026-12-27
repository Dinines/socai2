package com.bdw.storage.postgres

import com.bdw.pool.postgres.PostgresPool

private[bdw] object AgentUpdateRepository {
  // One statement per request. Never retry a write on an ambiguous result.
  def recordUpdate(task: String, request: String, skewSeconds: Int): String =
    execute("SELECT record_agent_update(CAST(? AS uuid), CAST(? AS jsonb), ?)::text") { statement =>
      statement.setString(1, task)
      statement.setString(2, request)
      statement.setInt(3, skewSeconds)
    }

  def claim(request: String, skewSeconds: Int): String =
    execute("SELECT claim_agent_update(CAST(? AS jsonb), ?)::text") { statement =>
      statement.setString(1, request)
      statement.setInt(2, skewSeconds)
    }

  private def execute(sql: String)(bind: java.sql.PreparedStatement => Unit): String = {
    val connection = PostgresPool.getConnection()
    try {
      val statement = connection.prepareStatement(sql)
      try {
        bind(statement)
        val rows = statement.executeQuery()
        try {
          require(rows.next())
          val result = rows.getString(1)
          require(result != null && !rows.next())
          result
        } finally rows.close()
      } finally statement.close()
    } finally connection.close()
  }
}
