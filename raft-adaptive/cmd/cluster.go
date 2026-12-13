package main

import (
	"net/rpc"
	"sort"
	"sync"

	r "raft"
)

// Cluster holds the client-side connections to a Raft cluster and tracks which
// node is believed to be the leader. It is shared by every client mode.
type Cluster struct {
	peers    map[int]string
	peerIDs  []int
	conns    map[int]*rpc.Client
	mu       sync.Mutex
	leaderID int
}

func NewCluster(confPath string) *Cluster {
	peers := r.ParseConfig(confPath)
	ids := make([]int, 0, len(peers))
	for id := range peers {
		ids = append(ids, id)
	}
	sort.Ints(ids)

	return &Cluster{
		peers:    peers,
		peerIDs:  ids,
		conns:    make(map[int]*rpc.Client),
		leaderID: -1,
	}
}

func (c *Cluster) getConn(id int) *rpc.Client {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.conns[id] == nil {
		conn, err := rpc.Dial("tcp", c.peers[id])
		if err != nil {
			return nil
		}
		c.conns[id] = conn
	}
	return c.conns[id]
}

func (c *Cluster) invalidateConn(id int) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.conns[id] != nil {
		c.conns[id].Close()
		c.conns[id] = nil
	}
	if c.leaderID == id {
		c.leaderID = -1
	}
}

// Execute sends a command to the cluster, following leader hints until a node
// accepts it as leader. It returns the state machine's reply and whether the
// command succeeded.
func (c *Cluster) Execute(command []byte) (string, bool) {
	c.mu.Lock()
	startID := c.leaderID
	c.mu.Unlock()

	// Build try list: cached leader first, then others
	tryList := make([]int, 0, len(c.peerIDs))
	if startID != -1 {
		tryList = append(tryList, startID)
	}
	for _, id := range c.peerIDs {
		if id != startID {
			tryList = append(tryList, id)
		}
	}

	tried := make(map[int]bool)
	for len(tryList) > 0 {
		id := tryList[0]
		tryList = tryList[1:]
		if tried[id] {
			continue
		}
		tried[id] = true

		conn := c.getConn(id)
		if conn == nil {
			continue
		}
		args := &r.ExecuteArgs{Command: command}
		reply := &r.ExecuteReply{}
		if err := conn.Call(r.Execute, args, reply); err != nil {
			c.invalidateConn(id)
			continue
		}
		if reply.IsLeader {
			c.mu.Lock()
			c.leaderID = id
			c.mu.Unlock()
			return string(reply.Value), reply.Success
		}
		// Use leader hint: prepend hinted node to front of remaining list
		if reply.LeaderID != -1 && !tried[reply.LeaderID] {
			c.mu.Lock()
			c.leaderID = reply.LeaderID
			c.mu.Unlock()
			tryList = append([]int{reply.LeaderID}, tryList...)
		}
	}
	return "", false
}
