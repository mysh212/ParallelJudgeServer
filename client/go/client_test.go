package judge

import (
	"fmt"
	"os"
	"testing"
)

var client *Client

func TestMain(m *testing.M) {
	if os.Getenv("TOKEN") == "" {
		fmt.Println("set the environment variable TOKEN to the token of the judge server")
		os.Exit(1)
	}
	// 创建一个client。 这句代码等价于  New("http://127.0.0.1:12358", os.Getenv("TOKEN"), 0)
	client = NewClient(
		WithEndpointURL("http://127.0.0.1:12358"),
		WithToken(os.Getenv("TOKEN")),
		WithTimeout(0),
	)
	os.Exit(m.Run())
}

func TestClient_Ping(t *testing.T) {
	resp, err := client.Ping()
	if err != nil {
		t.Errorf("unexpected error. error: %+v", err)
		return
	}
	if resp.Err() != nil {
		t.Errorf("unexpected error. error: %+v", resp.Err())
		return
	}

	if resp.RespData == nil {
		t.Error("resp.RespData unexpected nil")
		return
	}
}

func TestClient_CompileSpj(t *testing.T) {
	cSpjSrc := `
#include <stdio.h>
int main(){
    return 1;
}
`
	resp, err := client.CompileSpj(cSpjSrc, "2", CLangSPJCompile)
	if err != nil {
		t.Errorf("unexpected error. error: %+v", err)
		return
	}
	if resp.Err() != nil {
		t.Errorf("unexpected error. error: %+v", resp.Err())
		return
	}
	if resp.RespData == nil {
		t.Error("resp.RespData unexpected nil")
		return
	}
}
