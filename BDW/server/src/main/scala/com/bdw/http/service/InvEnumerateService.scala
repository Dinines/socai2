package com.bdw.http.service

import bdw_report.bdw_report.{ClientInvCommandResp, ClientInvFetchCommandReq}
import com.bdw.application.ProbeService.process_bdwInvClientInvRequest
import scalapb.json4s
import zio.{Task, ZIO}
import zio.http.Headers

object InvEnumerateService {
  def processInvEnumerateService(header: Headers): Task[String] = {
    ZIO.attempt {
      val request = new ClientInvFetchCommandReq()
        .withUuid(header.get("uuid").getOrElse(""))
        .withTs(header.get("ts").getOrElse("0").toLong)
        .withAgentGuid(header.get("agent_guid").getOrElse("default_agentGuid"))
      val resp: ClientInvCommandResp = process_bdwInvClientInvRequest(request)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
