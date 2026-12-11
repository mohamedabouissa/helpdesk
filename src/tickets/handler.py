"""Ticket API behind API Gateway (HTTP API, JWT authorizer).

Routes:
  GET   /tickets                    requesters: their own tickets, agents: all tickets
  POST  /tickets                    open a ticket
  GET   /tickets/{id}               one ticket, with download links for attachments
  PATCH /tickets/{id}               agents only: status, assignee, note
  POST  /tickets/{id}/attachments   get a pre-signed URL to upload a file to S3
"""
import base64
import json
import os
import re
import uuid

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import ClientError

import ticketlib as tl

TABLE = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
BUCKET = os.environ["ATTACHMENTS_BUCKET"]
UPDATES_TOPIC_ARN = os.environ["UPDATES_TOPIC_ARN"]

S3 = boto3.client("s3", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
SNS = boto3.client("sns")

URL_SECONDS = 900  # pre-signed links last 15 minutes


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def respond(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": tl.to_json(body),
    }


def parse_groups(raw):
    """HTTP API passes cognito:groups as a string such as "[agents]" or "[agents requesters]"."""
    if isinstance(raw, list):
        return set(raw)
    return {g for g in re.split(r"[\s,\[\]\"]+", raw or "") if g}


def read_body(event):
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        raise ApiError(400, "body must be JSON")
    if not isinstance(data, dict):
        raise ApiError(400, "body must be a JSON object")
    return data


# ---------- data access ----------

def load_ticket(ticket_id, user):
    item = TABLE.get_item(Key={"ticket_id": ticket_id}).get("Item")
    if not item:
        raise ApiError(404, "ticket not found")
    if not user["is_agent"] and item.get("requester") != user["email"]:
        raise ApiError(403, "not your ticket")
    return item


def list_tickets(user):
    items = []
    if user["is_agent"]:
        kwargs = {}
        while True:
            page = TABLE.scan(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    else:
        page = TABLE.query(
            IndexName="by_requester",
            KeyConditionExpression=Key("requester").eq(user["email"]),
            ScanIndexForward=False,
        )
        items = page.get("Items", [])
    items.sort(key=lambda t: t.get("created_at", ""), reverse=True)
    # The list view does not need the long fields
    for t in items:
        t.pop("history", None)
        t.pop("description", None)
    return items


def create_ticket(user, data):
    try:
        item = tl.new_ticket(
            title=data.get("title"),
            description=data.get("description"),
            priority=data.get("priority", "P3"),
            requester=user["email"],
            source="portal",
        )
    except ValueError as e:
        raise ApiError(400, str(e))
    TABLE.put_item(Item=item, ConditionExpression="attribute_not_exists(ticket_id)")
    return item


def update_ticket(user, ticket_id, data):
    if not user["is_agent"]:
        raise ApiError(403, "only agents can update tickets")
    current = load_ticket(ticket_id, user)

    sets = ["updated_at = :u", "history = list_append(if_not_exists(history, :empty), :h)"]
    values = {":u": tl.iso(tl.now()), ":empty": []}
    names = {}
    actions = []

    status = data.get("status")
    if status is not None:
        if status not in tl.STATUSES:
            raise ApiError(400, "status must be one of " + ", ".join(tl.STATUSES))
        sets.append("#s = :s")
        names["#s"] = "status"
        values[":s"] = status
        actions.append(f"Status {current.get('status')} -> {status}")

    assignee = data.get("assignee")
    if assignee is not None:
        assignee = str(assignee).strip().lower()[:200]
        sets.append("assignee = :a")
        values[":a"] = assignee
        actions.append(f"Assigned to {assignee or 'nobody'}")

    note = (data.get("note") or "").strip()[:1000]
    if note:
        actions.append("Note: " + note)

    if not actions:
        raise ApiError(400, "nothing to update")

    values[":h"] = [tl.history_entry(user["email"], a) for a in actions]
    update = {
        "Key": {"ticket_id": ticket_id},
        "UpdateExpression": "SET " + ", ".join(sets),
        "ExpressionAttributeValues": values,
        "ConditionExpression": "attribute_exists(ticket_id)",
        "ReturnValues": "ALL_NEW",
    }
    if names:
        update["ExpressionAttributeNames"] = names
    updated = TABLE.update_item(**update)["Attributes"]

    if status is not None and status != current.get("status"):
        notify_requester(updated, actions)
    return updated


def notify_requester(ticket, actions):
    """Email the requester through SNS. The subscription filter delivers it only to them."""
    requester = ticket.get("requester", "")
    if not requester:
        return
    lines = [
        f"Ticket {ticket['ticket_id']}: {ticket.get('title', '')}",
        f"Status: {ticket.get('status')}",
        f"Assigned to: {ticket.get('assignee') or 'not assigned yet'}",
        "",
        "Changes:",
    ] + ["  - " + a for a in actions]
    SNS.publish(
        TopicArn=UPDATES_TOPIC_ARN,
        Subject=tl.ascii_line(f"[{ticket['ticket_id']}] {ticket.get('status')}: {ticket.get('title', '')}"),
        Message="\n".join(lines),
        MessageAttributes={"requester": {"DataType": "String", "StringValue": requester}},
    )


def add_attachment(user, ticket_id, data):
    load_ticket(ticket_id, user)  # access check
    filename = re.sub(r"[^A-Za-z0-9._-]+", "_", str(data.get("filename") or "file"))[-100:]
    content_type = str(data.get("content_type") or "application/octet-stream")[:100]
    key = f"{ticket_id}/{uuid.uuid4().hex[:8]}-{filename}"
    upload_url = S3.generate_presigned_url(
        "put_object",
        Params={"Bucket": BUCKET, "Key": key, "ContentType": content_type},
        ExpiresIn=URL_SECONDS,
    )
    TABLE.update_item(
        Key={"ticket_id": ticket_id},
        UpdateExpression="SET attachments = list_append(if_not_exists(attachments, :empty), :k), "
        "history = list_append(if_not_exists(history, :empty), :h), updated_at = :u",
        ExpressionAttributeValues={
            ":k": [key],
            ":empty": [],
            ":h": [tl.history_entry(user["email"], "Attached " + filename)],
            ":u": tl.iso(tl.now()),
        },
    )
    return {"upload_url": upload_url, "key": key, "content_type": content_type}


def with_download_links(item):
    item["attachment_links"] = [
        {
            "name": key.split("/", 1)[-1].split("-", 1)[-1],
            "url": S3.generate_presigned_url(
                "get_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=URL_SECONDS
            ),
        }
        for key in item.get("attachments", [])
    ]
    return item


# ---------- entry point ----------

def lambda_handler(event, context):
    claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
    groups = parse_groups(claims.get("cognito:groups"))
    user = {"email": str(claims.get("email", "")).lower(), "is_agent": "agents" in groups}
    route = event.get("routeKey", "")
    ticket_id = (event.get("pathParameters") or {}).get("id", "")

    try:
        if route == "GET /tickets":
            return respond(200, {"tickets": list_tickets(user), "me": user})
        if route == "POST /tickets":
            return respond(201, create_ticket(user, read_body(event)))
        if route == "GET /tickets/{id}":
            return respond(200, with_download_links(load_ticket(ticket_id, user)))
        if route == "PATCH /tickets/{id}":
            return respond(200, update_ticket(user, ticket_id, read_body(event)))
        if route == "POST /tickets/{id}/attachments":
            return respond(201, add_attachment(user, ticket_id, read_body(event)))
        return respond(404, {"error": "unknown route " + route})
    except ApiError as e:
        return respond(e.status, {"error": e.message})
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return respond(404, {"error": "ticket not found"})
        raise
