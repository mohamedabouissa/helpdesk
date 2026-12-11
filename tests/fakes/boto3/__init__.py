"""Tiny in-memory stand-in for boto3, just enough to exercise the handlers."""
import re
from botocore.exceptions import ClientError

TABLES = {}
CALLS = []

def _split_top(s):
    parts, depth, cur = [], 0, ""
    for ch in s:
        if ch == "(": depth += 1
        if ch == ")": depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur); cur = ""
        else:
            cur += ch
    parts.append(cur)
    return [p.strip() for p in parts if p.strip()]

class FakeTable:
    def __init__(self, name):
        self.name = name; self.items = {}
    def put_item(self, Item, ConditionExpression=None):
        if ConditionExpression and "attribute_not_exists" in ConditionExpression and Item["ticket_id"] in self.items:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        self.items[Item["ticket_id"]] = dict(Item)
    def get_item(self, Key):
        it = self.items.get(Key["ticket_id"])
        return {"Item": dict(it)} if it else {}
    def scan(self, **kw):
        return {"Items": [dict(v) for v in self.items.values()]}
    def query(self, IndexName, KeyConditionExpression, ScanIndexForward=True):
        val = KeyConditionExpression.value
        return {"Items": [dict(v) for v in self.items.values() if v.get("requester") == val]}
    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ConditionExpression=None,
                    ExpressionAttributeNames=None, ReturnValues=None):
        names = ExpressionAttributeNames or {}; vals = ExpressionAttributeValues
        it = self.items.get(Key["ticket_id"])
        if ConditionExpression:
            if "attribute_exists" in ConditionExpression and it is None:
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
            for left, right in re.findall(r"(#?\w+) = (:\w+)", ConditionExpression):
                attr = names.get(left, left)
                if it is None or it.get(attr) != vals[right]:
                    raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
        if it is None:
            it = {"ticket_id": Key["ticket_id"]}; self.items[Key["ticket_id"]] = it
        assert UpdateExpression.startswith("SET ")
        for part in _split_top(UpdateExpression[4:]):
            left, right = [x.strip() for x in part.split("=", 1)]
            attr = names.get(left, left)
            m = re.match(r"list_append\(if_not_exists\((\w+), (:\w+)\), (:\w+)\)", right)
            if m:
                it[attr] = list(it.get(m.group(1), vals[m.group(2)])) + list(vals[m.group(3)])
            else:
                it[attr] = vals[right]
        return {"Attributes": dict(it)}

class _Res:
    def Table(self, name):
        return TABLES.setdefault(name, FakeTable(name))

class FakeClient:
    def __init__(self, svc): self.svc = svc; self.objects = {}; self.schedules = {}
    def generate_presigned_url(self, op, Params, ExpiresIn):
        CALLS.append(("presign", op, Params)); return "https://example/" + Params["Key"]
    def publish(self, **kw):
        assert len(kw["Subject"]) <= 100 and "\n" not in kw["Subject"]
        CALLS.append(("publish", kw))
    def get_object(self, Bucket, Key):
        import io
        return {"Body": io.BytesIO(self.objects[Key])}
    def create_schedule(self, **kw):
        if kw["Name"] in self.schedules:
            raise ClientError({"Error": {"Code": "ConflictException"}}, "CreateSchedule")
        self.schedules[kw["Name"]] = kw; CALLS.append(("create_schedule", kw))
    def delete_schedule(self, Name, GroupName):
        if Name not in self.schedules:
            raise ClientError({"Error": {"Code": "ResourceNotFoundException"}}, "DeleteSchedule")
        del self.schedules[Name]; CALLS.append(("delete_schedule", Name))

CLIENTS = {}
def resource(svc, **kw): return _Res()
def client(svc, **kw): return CLIENTS.setdefault(svc, FakeClient(svc))
