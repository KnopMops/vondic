package db

import (
	"log"
	"os"
	"time"

	"gorm.io/driver/postgres"
	"gorm.io/gorm"
	"gorm.io/gorm/logger"
)

type Database struct {
	DB *gorm.DB
}

func NewDatabase(dsn string, debug bool) (*Database, error) {
	logLevel := logger.Warn
	if os.Getenv("GORM_DEBUG") == "true" || (debug && os.Getenv("VERBOSE_SQL") == "true") {
		logLevel = logger.Info
	}

	customLogger := logger.New(
		log.New(os.Stdout, "\r\n", log.LstdFlags),
		logger.Config{
			SlowThreshold:             200 * time.Millisecond,
			LogLevel:                  logLevel,
			IgnoreRecordNotFoundError: true, // Prevents noisy 'record not found' logs
			Colorful:                  false,
		},
	)

	config := &gorm.Config{
		Logger: customLogger,
	}

	db, err := gorm.Open(postgres.Open(dsn), config)
	if err != nil {
		return nil, err
	}

	sqlDB, err := db.DB()
	if err != nil {
		return nil, err
	}

	sqlDB.SetMaxIdleConns(10)
	sqlDB.SetMaxOpenConns(50)
	sqlDB.SetConnMaxLifetime(time.Hour)

	log.Println("[Database] Connected to PostgreSQL successfully")
	return &Database{DB: db}, nil
}
