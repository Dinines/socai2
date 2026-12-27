package com.bdw.http.controller

import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.channels.{Channels, SeekableByteChannel}
import java.nio.file.{Files, OpenOption, Path, Paths, SecureDirectoryStream}
import java.nio.file.attribute.BasicFileAttributeView
import java.nio.file.LinkOption.NOFOLLOW_LINKS
import java.nio.file.StandardOpenOption.READ
import java.security.MessageDigest
import org.apache.commons.codec.binary.Hex
import scala.collection.JavaConverters._

private[controller] object AgentPackageFile {
  // Walk from the filesystem root using descriptor-relative opens, including
  // configured ancestors. A provider without SecureDirectoryStream fails closed.
  def verified(root: Path, digest: String, size: Long): InputStream = {
    require(root.isAbsolute && root.getNameCount > 0 && root.normalize() == root)
    require(digest.matches("[0-9a-f]{64}") && size > 0)
    val name = Paths.get(digest + ".tar")
    var channel: SeekableByteChannel = null
    var transferred = false
    try {
      var directory = Files.newDirectoryStream(root.getRoot)
      try {
        for (part <- root.iterator().asScala) {
          val current = directory.asInstanceOf[SecureDirectoryStream[Path]]
          directory = current.newDirectoryStream(part, NOFOLLOW_LINKS)
          current.close()
        }
        val parent = directory.asInstanceOf[SecureDirectoryStream[Path]]
        val view = parent.getFileAttributeView(name, classOf[BasicFileAttributeView], NOFOLLOW_LINKS)
        val attrs = view.readAttributes()
        require(attrs.isRegularFile && attrs.size() == size)
        channel = parent.newByteChannel(name, Set[OpenOption](READ, NOFOLLOW_LINKS).asJava)
        require(channel.size() == size && attrs.fileKey() != null &&
          view.readAttributes().fileKey() == attrs.fileKey())
      } finally directory.close()

      // Verify and serve the same descriptor in the read-only release directory.
      val hash = MessageDigest.getInstance("SHA-256")
      val block = ByteBuffer.allocate(65536)
      var remaining = size
      while (remaining > 0) {
        block.clear()
        block.limit(math.min(remaining, block.capacity().toLong).toInt)
        val n = channel.read(block)
        require(n > 0)
        hash.update(block.array(), 0, n)
        remaining -= n
      }
      require(channel.size() == size && Hex.encodeHexString(hash.digest()) == digest)
      channel.position(0)
      val stream = Channels.newInputStream(channel)
      transferred = true
      stream
    } finally {
      if (!transferred && channel != null) channel.close()
    }
  }
}
