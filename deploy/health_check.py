import xmlrpc.client

if __name__ == "__main__":
    try:
        with xmlrpc.client.ServerProxy("http://localhost:9005/RPC2") as server:
            info = server.supervisor.getAllProcessInfo()
            error_states = list(filter(lambda x: x["state"] != 20, info))
            exit(1 if error_states else 0)
    except Exception as e:
        print(repr(e))
        exit(1)
