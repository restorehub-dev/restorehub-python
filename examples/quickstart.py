from restorehub import PlanError, RestoreHub

with RestoreHub() as client:  # reads RESTOREHUB_API_KEY
    for server in client.servers.iter_servers():
        print(server["id"], server.get("name"))
    try:
        client.backups.create_backups("SERVER_ID", {})
    except PlanError as e:
        print("upgrade needed:", e.required_plan, e.upgrade_url)
