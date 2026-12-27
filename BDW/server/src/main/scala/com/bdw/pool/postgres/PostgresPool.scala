package com.bdw.pool.postgres

import com.alibaba.druid.pool.DruidDataSource
import com.bdw.config.BConfig._
import java.sql.{Connection, SQLException}

object PostgresPool {
  private val ds = new DruidDataSource()
  ds.setDriverClassName("org.postgresql.Driver")
  ds.setUrl(pgUrl)
  ds.addConnectionProperty("currentSchema", pgSchema)
  ds.setUsername(pgUser)
  ds.setPassword(pgPassword)
  ds.setMaxWait(pgWaitMs.toLong)
  ds.setConnectTimeout(pgConnectMs)
  ds.setMaxActive(pgMaxConnections)
  ds.setInitExceptionThrow(true)
  ds.setBreakAfterAcquireFailure(true)
  ds.setConnectionErrorRetryAttempts(0)
  ds.setValidationQuery("SELECT 1")
  ds.setTestOnBorrow(true)
  ds.setUseGlobalDataSourceStat(false)

  def getConnection(): Connection = ds.getConnection(pgWaitMs.toLong)

  // PostgreSQL silently skips missing schemas in search_path. Refuse startup instead.
  def verifySchema(): Unit = {
    val con = getConnection()
    try {
      val st = con.prepareStatement("SELECT current_schema(), to_regclass(?), to_regclass(?)")
      try {
        st.setString(1, pgSchema + ".\"0508_device\"")
        st.setString(2, pgSchema + ".alert")
        val rs = st.executeQuery()
        try {
          if (!rs.next() || rs.getString(1) != pgSchema || rs.getString(2) == null || rs.getString(3) == null)
            throw new SQLException("BDW schema missing, inaccessible or incomplete")
        } finally rs.close()
      } finally st.close()
    } finally con.close()
  }

  def close(): Unit = ds.close()
}
