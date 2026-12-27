package com.bdw.storage.redis

import com.bdw.pool.redis.Sedis
import java.util.UUID

private[bdw] object RegistrationLock {
  private val key = "agent_board"

  def withLock[A](sedis: Sedis)(register: => A): A = {
    // A later request from the same agent can own the key after expiry.
    val owner = UUID.randomUUID().toString
    while (!sedis.getDistLock(key, owner, 30)) {
      Thread.sleep(2000)
    }
    try register
    finally sedis.rmDiskLock(key, owner)
  }
}
