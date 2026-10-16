package notify

import (
	"context"
	"encoding/json"
	"log"
	"sync"
	"time"

	amqp "github.com/rabbitmq/amqp091-go"
)

type Notifier struct {
	rabbitURL string
	conn      *amqp.Connection
	ch        *amqp.Channel
	mu        sync.Mutex
	stopCh    chan struct{}
}

func NewNotifier(rabbitURL string) *Notifier {
	n := &Notifier{
		rabbitURL: rabbitURL,
		stopCh:    make(chan struct{}),
	}
	n.connect()
	go n.reconnectLoop()
	return n
}

func (n *Notifier) reconnectLoop() {
	backoff := 2 * time.Second
	for {
		select {
		case <-n.stopCh:
			return
		case <-time.After(backoff):
			n.mu.Lock()
			needsConn := n.conn == nil || n.conn.IsClosed()
			needsChan := n.ch == nil || n.ch.IsClosed()
			n.mu.Unlock()

			if needsConn || needsChan {
				if n.connect() {
					backoff = 2 * time.Second
				} else {
					if backoff < 10*time.Second {
						backoff += 2 * time.Second
					}
				}
			}
		}
	}
}

func (n *Notifier) connect() bool {
	n.mu.Lock()
	defer n.mu.Unlock()

	// 1. Ensure TCP connection is active
	if n.conn == nil || n.conn.IsClosed() {
		if n.ch != nil {
			_ = n.ch.Close()
			n.ch = nil
		}
		conn, err := amqp.Dial(n.rabbitURL)
		if err != nil {
			log.Printf("[Notifier] RabbitMQ connecting to %s... (%v)", n.rabbitURL, err)
			return false
		}
		n.conn = conn
	}

	// 2. Ensure Channel is active
	if n.ch == nil || n.ch.IsClosed() {
		ch, err := n.conn.Channel()
		if err != nil {
			log.Printf("[Notifier] RabbitMQ channel open failed: %v", err)
			_ = n.conn.Close()
			n.conn = nil
			return false
		}

		_, err = ch.QueueDeclare(
			"push_queue", // name
			true,         // durable
			false,        // delete when unused
			false,        // exclusive
			false,        // no-wait
			nil,          // arguments
		)
		if err != nil {
			log.Printf("[Notifier] RabbitMQ queue declare failed: %v", err)
			_ = ch.Close()
			_ = n.conn.Close()
			n.conn = nil
			n.ch = nil
			return false
		}
		n.ch = ch
		log.Println("[Notifier] Connected to RabbitMQ push_queue successfully")
	}

	return true
}

func (n *Notifier) PushNotifyUser(userID, title, body string, data map[string]interface{}) bool {
	payload := map[string]interface{}{
		"type":    "notification",
		"user_id": userID,
		"title":   title,
		"body":    body,
		"data":    data,
	}
	return n.publish("push_queue", payload)
}

func (n *Notifier) PushCallUser(userID string, callData map[string]interface{}) bool {
	payload := map[string]interface{}{
		"type":      "call",
		"user_id":   userID,
		"call_data": callData,
	}
	return n.publish("push_queue", payload)
}

func (n *Notifier) publish(queueName string, payload map[string]interface{}) bool {
	n.mu.Lock()
	defer n.mu.Unlock()

	if n.ch == nil || n.ch.IsClosed() || n.conn == nil || n.conn.IsClosed() {
		return false
	}

	bytes, err := json.Marshal(payload)
	if err != nil {
		return false
	}

	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()

	err = n.ch.PublishWithContext(
		ctx,
		"",        // exchange
		queueName, // routing key
		false,     // mandatory
		false,     // immediate
		amqp.Publishing{
			DeliveryMode: amqp.Persistent,
			ContentType:  "application/json",
			Body:         bytes,
		},
	)
	if err != nil {
		log.Printf("[Notifier] RabbitMQ publish to '%s' failed: %v", queueName, err)
		return false
	}

	return true
}

func (n *Notifier) Close() {
	close(n.stopCh)
	n.mu.Lock()
	defer n.mu.Unlock()
	if n.ch != nil {
		_ = n.ch.Close()
		n.ch = nil
	}
	if n.conn != nil {
		_ = n.conn.Close()
		n.conn = nil
	}
}
