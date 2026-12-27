package com.bdw.storage.redis

import com.bdw.pool.redis.{JedisPool, Sedis}

private[bdw] object InvestigationWindow {
  // Preserve the existing direct window check, including its sliding refresh.
  def shouldInvestigate(agentGuid: String, sedis: => Sedis): Boolean =
    advance(agentGuid, sedis.get, sedis.set)(())

  // Called under the agent transaction lock. A failed GET is not an empty window.
  def onAlert(agentGuid: String)(createTasks: => Unit): Unit = {
    val jedis = JedisPool.getRedisConnection().getOrElse(throw new IllegalStateException("Redis unavailable"))
    try {
      advance(agentGuid, key => Option(jedis.get(key)), (key, value) => jedis.set(key, value) == "OK")(createTasks)
    } finally jedis.close()
  }

  private def advance(agentGuid: String, read: String => Option[String],
                      write: (String, String) => Boolean)(createTasks: => Unit): Boolean = {
    val now = System.currentTimeMillis() / 1000
    val key = agentGuid + "_inv_p"
    val allowed = read(key).forall(previous => now - previous.toLong >= 60)
    if (allowed) createTasks
    if (!write(key, now.toString)) throw new IllegalStateException("Investigation window refresh failed")
    allowed
  }
}
