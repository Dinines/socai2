package com.bdw.storage.postgres

import com.bdw.pool.postgres.PostgresPool

private[bdw] object AgentPackageRepository {
  // Consumes the request nonce. Never retry if the database outcome is ambiguous.
  def open(agent: String, task: String, sent: Long, nonce: String, skew: Int): Option[String] = {
    val connection = PostgresPool.getConnection()
    try {
      val statement = connection.prepareStatement(
        "SELECT open_agent_update_package(?,CAST(? AS uuid),?,?,?)::text")
      try {
        statement.setString(1, agent)
        statement.setString(2, task)
        statement.setLong(3, sent)
        statement.setString(4, nonce)
        statement.setInt(5, skew)
        val rows = statement.executeQuery()
        try {
          require(rows.next())
          val result = Option(rows.getString(1))
          require(!rows.next())
          result
        } finally rows.close()
      } finally statement.close()
    } finally connection.close()
  }
}
