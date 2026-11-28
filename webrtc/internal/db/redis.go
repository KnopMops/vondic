package db

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"strings"
	"time"

	"github.com/redis/go-redis/v9"
)

type UserSessionPayload struct {
	ID              string `json:"id"`
	UserID          string `json:"user_id"`
	Username        string `json:"username"`
	Email           string `json:"email"`
	Role            string `json:"role"`
	AvatarURL       string `json:"avatar_url"`
	IsBlocked       int    `json:"is_blocked"`
	IsBlockedSystem int    `json:"is_blocked_system"`
	DeviceType      string `json:"device_type"`
	SessionID       string `json:"session_id"`
	CreatedAt       string `json:"created_at"`
	ExpiresAt       string `json:"expires_at"`
}

type RedisClient struct {
	client *redis.Client
}

func NewRedisClient(redisURL string) *RedisClient {
	if redisURL == "" {
		return nil
	}

	opts, err := redis.ParseURL(redisURL)
	if err != nil {
		log.Printf("[Redis] Warning: Failed to parse REDIS_URL (%s): %v", redisURL, err)
		return nil
	}

	rdb := redis.NewClient(opts)
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()

	if err := rdb.Ping(ctx).Err(); err != nil {
		log.Printf("[Redis] Warning: Redis connection failed (%s): %v. Real-time session cache disabled.", redisURL, err)
		return nil
	}

	log.Println("[Redis] Connected to Redis session cache successfully (30-day session TTL)")
	return &RedisClient{client: rdb}
}

func (r *RedisClient) Close() error {
	if r != nil && r.client != nil {
		return r.client.Close()
	}
	return nil
}

// GetUserSession читает сессию по ключу `session:{sha256(token)}` (общий формат с FastAPI).
// key — SHA-256 полного токена (crypto.HashToken), а не сам токен и не его lookup-часть.
func (r *RedisClient) GetUserSession(ctx context.Context, key string) (*User, error) {
	if r == nil || r.client == nil || key == "" {
		return nil, fmt.Errorf("redis not available")
	}

	redisKey := key
	if !strings.HasPrefix(redisKey, "session:") {
		redisKey = "session:" + key
	}

	data, err := r.client.Get(ctx, redisKey).Result()
	if err != nil {
		return nil, err
	}

	var payload UserSessionPayload
	if err := json.Unmarshal([]byte(data), &payload); err != nil {
		return nil, err
	}

	uid := payload.UserID
	if uid == "" {
		uid = payload.ID
	}
	if uid == "" {
		return nil, fmt.Errorf("session contains empty user_id")
	}

	uname := payload.Username
	avatar := payload.AvatarURL
	role := payload.Role
	if role == "" {
		role = "user"
	}
	blocked := payload.IsBlocked

	return &User{
		ID:        uid,
		Username:  &uname,
		AvatarURL: &avatar,
		Role:      &role,
		IsBlocked: &blocked,
	}, nil
}

// SetUserSession saves user session into Redis with given TTL (default 30 days = 2592000s).
// key — SHA-256 полного токена (crypto.HashToken).
func (r *RedisClient) SetUserSession(ctx context.Context, key string, user *User, sessionID string, ttl time.Duration) error {
	if r == nil || r.client == nil || key == "" || user == nil {
		return nil
	}

	if ttl <= 0 {
		ttl = 30 * 24 * time.Hour // 30 days default
	}

	redisKey := key
	if !strings.HasPrefix(redisKey, "session:") {
		redisKey = "session:" + key
	}

	uname := ""
	if user.Username != nil {
		uname = *user.Username
	}
	avatar := ""
	if user.AvatarURL != nil {
		avatar = *user.AvatarURL
	}
	role := "user"
	if user.Role != nil {
		role = *user.Role
	}
	blocked := 0
	if user.IsBlocked != nil {
		blocked = *user.IsBlocked
	}

	payload := UserSessionPayload{
		ID:        user.ID,
		UserID:    user.ID,
		Username:  uname,
		AvatarURL: avatar,
		Role:      role,
		IsBlocked: blocked,
		SessionID: sessionID,
		CreatedAt: time.Now().UTC().Format(time.RFC3339),
		ExpiresAt: time.Now().UTC().Add(ttl).Format(time.RFC3339),
	}

	bytes, err := json.Marshal(payload)
	if err != nil {
		return err
	}

	return r.client.Set(ctx, redisKey, string(bytes), ttl).Err()
}
