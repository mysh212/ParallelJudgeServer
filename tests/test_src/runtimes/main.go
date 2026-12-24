package main

import (
	"bufio"
	"fmt"
	"math/rand"
	"os"
	"runtime"
	"sync"
	"time"
)

func main() {
	var n int64
	fmt.Fscan(bufio.NewReader(os.Stdin), &n)
	sums := make([]int64, 4)
	var group sync.WaitGroup
	for i := range sums {
		i := i
		group.Add(1)
		go func() {
			defer group.Done()
			// more than one thread, and enough work for the scheduler to interrupt it with signals
			runtime.LockOSThread()
			for j := int64(i + 1); j <= n; j += 4 {
				sums[i] += j
			}
			time.Sleep(time.Duration(rand.Intn(20)) * time.Millisecond)
		}()
	}
	group.Wait()
	runtime.GC()
	fmt.Println(sums[0] + sums[1] + sums[2] + sums[3])
}
