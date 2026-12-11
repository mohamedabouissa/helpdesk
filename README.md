# Serverless IT Service Desk on AWS, built entirely with Terraform

CSCI E-90 final project, Mohamed Abouissa.

A ticketing system where requesters sign in and open tickets (or email them in), agents work the queue, and every ticket gets its own SLA timer. If a ticket is still **Open** when its timer runs out, the on-call agent gets an escalation email. Everything is defined in Terraform and deployed by GitHub Actions through OIDC, with no stored AWS keys.

## Architecture

| Layer | AWS service | What it does |
|---|---|---|
| Portal | S3 + CloudFront (Origin Access Control) | Single-page ticket portal over HTTPS |
| Sign-in | Cognito user pool, groups `requesters` / `agents` | Issues the JWT the API checks |
| API | API Gateway HTTP API + JWT authorizer | `GET/POST /tickets`, `GET/PATCH /tickets/{id}`, `POST /tickets/{id}/attachments` |
| Logic | Lambda (Python 3.12) x4 | tickets, email-intake, sla-scheduler, escalation |
| Data | DynamoDB (Streams on, PITR on) | Tickets table + `by_requester` index |
| Files | S3 + pre-signed URLs | Browser uploads attachments straight to S3 |
| Email in | Route 53 zone `help.2zcloud.net`, SES receipt rule, S3 | Email to `support@help.2zcloud.net` becomes a ticket |
| SLA timers | DynamoDB Stream -> EventBridge Scheduler (one `at()` schedule per ticket) | Fires the escalation Lambda at the deadline |
| Notifications | SNS | `escalations` -> on-call; `ticket-updates` -> each requester (filter policy) |
| Monitoring | CloudWatch Logs (14-day retention) + an error alarm per Lambda | Alarms email the on-call topic |
| Delivery | Terraform, S3 backend with native locking, GitHub Actions + OIDC, Checkov | Plan on PR, apply on merge, daily drift check |

```
helpdesk/
├── bootstrap/            one-time: state bucket + GitHub OIDC role (local state)
├── infra/                the project
│   ├── main.tf           wires the modules together
│   ├── demo.tfvars       2-minute P1 SLA for the live demo
│   └── modules/
│       ├── lambda/       reusable: function + own IAM role + log group + error alarm
│       ├── auth/  data/  notify/  api/  sla/  email/  web/
├── src/                  Lambda code (common/ticketlib.py is shared)
├── web/index.html.tftpl  portal page; Terraform fills in the API URL and client ID
├── tests/                Lambda logic tests with in-memory AWS fakes (run in the pipeline)
└── .github/workflows/terraform.yml
```

---

## Runbook (Windows PowerShell)

### 0. Tools (once)

- AWS CLI v2, Terraform **1.10 or newer**, Git
- `aws configure` with an admin user in your own AWS account; region `us-east-1`
- Check: `aws sts get-caller-identity` and `terraform version`

### 1. Put the code on GitHub

```powershell
cd helpdesk
git init -b main
git add .
git commit -m "Initial commit"
# create an empty repo named helpdesk on github.com, then:
git remote add origin https://github.com/<you>/helpdesk.git
git push -u origin main
```

The **apply** run that this push triggers will fail (red X) because the repo variables don't exist yet. That's expected until step 8.

### 2. Bootstrap (state bucket + OIDC role), about 1 minute

```powershell
cd bootstrap
terraform init
terraform apply -var="github_repo=<you>/helpdesk"
```

Write down the two outputs: `state_bucket` and `github_role_arn`.

> If apply says the GitHub OIDC provider already exists, import it:
> `terraform import aws_iam_openid_connect_provider.github arn:aws:iam::<account-id>:oidc-provider/token.actions.githubusercontent.com`

### 3. Settings for the project

```powershell
cd ..\infra
copy backend.hcl.example backend.hcl            # put state_bucket in it
copy terraform.tfvars.example terraform.tfvars  # fill in your emails and a password
```

Gmail plus-addresses work well: `you+agent@gmail.com`, `you+requester@gmail.com` and `you+oncall@gmail.com` all land in one inbox.

### 4. First deploy from your laptop, about 8 minutes (CloudFront is the slow part)

```powershell
terraform init -backend-config=backend.hcl
terraform fmt -recursive
terraform validate
terraform plan  -var-file=terraform.tfvars -var-file=demo.tfvars
terraform apply -var-file=terraform.tfvars -var-file=demo.tfvars
```

Outputs to keep: `portal_url`, `help_desk_address`, `email_name_servers`.

After the first apply, commit the files that `terraform fmt` changed and the new `.terraform.lock.hcl`:

```powershell
cd ..
git add .
git commit -m "Format and provider lock file"
git push
```

This push triggers another apply run that also fails until step 8. Ignore it.

### 5. Point help.2zcloud.net at Route 53 (once, at Namecheap)

Namecheap → Domain List → 2zcloud.net → **Advanced DNS** → Add new record, **four times**:

| Type | Host | Value |
|---|---|---|
| NS Record | `help` | first name server from `email_name_servers` (no trailing dot) |
| NS Record | `help` | second |
| NS Record | `help` | third |
| NS Record | `help` | fourth |

Your Microsoft 365 records for 2zcloud.net are not affected. Check it worked: `nslookup -type=NS help.2zcloud.net`, then **SES console → Identities → help.2zcloud.net** shows *Verified* (minutes, sometimes up to an hour).

### 6. Confirm the SNS emails

Click **Confirm subscription** in each AWS Notification email: one for on-call and one per requester. No confirmation means no email.

### 7. Smoke test

1. Open `portal_url`, sign in as the requester, open a **P1** with a screenshot attached.
2. In a private window, sign in as the agent. The ticket is in **All tickets**.
3. Wait 2 minutes without touching it. The on-call inbox gets **[SLA BREACH]**, and the ticket shows *escalated*.
4. Open a second P1, and as the agent click **Assign to me** within 2 minutes. No escalation comes, and the requester gets a status email.
5. Email `support@help.2zcloud.net` with subject `URGENT printer down`. A P1 ticket with source *email* appears within about 30 seconds.

Where to look when something is off: **CloudWatch → Log groups → /aws/lambda/helpdesk-***, and **EventBridge → Schedules → group helpdesk-sla**.

### 8. Turn on the pipeline

GitHub repo → Settings → Secrets and variables → **Actions**:

- **Variables:** `AWS_ROLE_ARN` = `github_role_arn`, `TF_STATE_BUCKET` = `state_bucket`
- **Secret:** `TFVARS` = paste the whole content of `infra/terraform.tfvars`

Test it:

```powershell
git checkout -b change-p2-sla
# edit infra/demo.tfvars: P2 = 10
git commit -am "Raise P2 SLA to 10 minutes"
git push -u origin change-p2-sla
```

Open the pull request. The workflow posts the **plan** and the **Checkov** results as a comment. **Merge**, and the `apply` job deploys it.

### 9. Drift demo

Lambda console → `helpdesk-tickets` → Configuration → General → set timeout **10 → 30** → Save. Then either:

- run `terraform plan -var-file=terraform.tfvars -var-file=demo.tfvars` locally, which shows `timeout = 30 -> 10`, or
- GitHub → Actions → terraform → **Run workflow**. The drift job fails with *Drift detected*.

Fix it with `terraform apply` (or merge any PR).

### 10. Tear down

```powershell
cd infra
terraform destroy -var-file=terraform.tfvars -var-file=demo.tfvars
```

Leave `bootstrap/` in place until the course is graded. To remove it too: `cd ..\bootstrap; terraform destroy -var="github_repo=<you>/helpdesk"` (empty the state bucket's versions first). You can delete the four `help` NS records at Namecheap afterward.

---

## Design notes (good interview talking points)

- **Least privilege per function.** Each Lambda has its own role with only the actions it needs. The scheduler gets a separate role that can only invoke the escalation function.
- **Event-driven SLA.** No polling or cron. Each ticket gets exactly one one-time schedule that deletes itself after it runs. Resolving a ticket deletes its schedule.
- **Idempotent escalation.** A conditional update (`status = Open AND escalated = false`) means a retry can't page twice.
- **Tested before deploy.** `python tests/test_flow.py` runs the whole ticket lifecycle (create, access rules, SLA schedule, escalation, resolve, email intake) against in-memory fakes. The pipeline runs it on every pull request.
- **No secrets in the repo.** OIDC instead of access keys, `terraform.tfvars` comes from a GitHub secret, and state lives in a versioned, encrypted bucket with native S3 locking.
- **Known trade-offs.** The demo password sits in Terraform state, which is fine for a demo but production would use self-service sign-up or SSO. The deploy role has AdministratorAccess limited to one repo by its trust policy. Checkov runs report-only, and its open findings (for example, customer-managed KMS keys) are documented, not hidden.

## Cost

Everything is pay-per-use, so a weekend of testing costs cents. The fixed cost is the Route 53 hosted zone at $0.50 per month. Run `terraform destroy` when you're done.
