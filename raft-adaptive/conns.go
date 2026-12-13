package raft

import (
	"fmt"
	"net"
	"net/rpc"

	"github.com/pkg/errors"
)

func (r *Raft) dialRPCToPeer(peerID int) error {
	if peerID == r.me {
		return nil
	}
	client, err := rpc.Dial("tcp", r.peerIPPort[peerID])
	if err != nil {
		logMsg := fmt.Sprintf("Failed to connect to peer %d at %s: %v", peerID, r.peerIPPort[peerID], err)
		r.logPut(logMsg, PURPLE)
		return errors.WithStack(err)
	}
	r.mu.Lock()
	r.rpcConns[peerID] = client
	r.mu.Unlock()
	msg := fmt.Sprintf("Connected to peer %d at %s", peerID, r.peerIPPort[peerID])
	r.logPut(msg, GREEN)
	return nil
}

func (r *Raft) dialRPCToAllPeers() error {
	for peerID := range r.peerIPPort {
		if peerID != r.me {
			logMsg := fmt.Sprintf("Dialing RPC to peer %d at %s", peerID, r.peerIPPort[peerID])
			r.logPut(logMsg, CYAN)
			go r.dialRPCToPeer(peerID)
		}
	}
	return nil
}

// listenRPC binds this node's address. It is called synchronously from New so
// that a bind failure — a port already in use, typically a second node started
// with the same --id — is reported instead of leaving a node that never
// participates in the cluster.
func (r *Raft) listenRPC(peerIPPort map[int]string) (net.Listener, error) {
	_ = rpc.Register(r)
	l, err := net.Listen("tcp", peerIPPort[r.me])
	if err != nil {
		return nil, errors.WithStack(err)
	}
	msg := fmt.Sprintf("Listening for RPC connections on %s", peerIPPort[r.me])
	r.logPut(msg, PURPLE)
	return l, nil
}

func (r *Raft) serveRPC(l net.Listener) {
	peerIPPort := r.peerIPPort
	for {
		logMsg := fmt.Sprintf("Waiting to accept RPC connection on %s", peerIPPort[r.me])
		r.logPut(logMsg, CYAN)
		conn, err := l.Accept()
		if err != nil {
			logMsg := fmt.Sprintf("Failed to accept RPC connection: %v", err)
			r.logPut(logMsg, PURPLE)
			continue
		}
		go rpc.ServeConn(conn)
	}
}
