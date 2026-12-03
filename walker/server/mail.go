// Mailer: letters through a mailbox of a mail service over SMTP (net/smtp):
// port 465 - TLS from the start (smtp_security ssl), port 587 - STARTTLS, none -
// without encryption (a local test server only). Subject and text in UTF-8.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"crypto/tls"
	"encoding/base64"
	"errors"
	"fmt"
	"mime"
	"net"
	"net/mail"
	"net/smtp"
	"strings"
	"time"
)

type Mailer struct {
	host     string
	port     int
	security string
	user     string
	password string
	from     string
}

func NewMailer(settings *Settings) *Mailer {
	mailer := &Mailer{
		host:     settings.Text("smtp_host", ""),
		port:     settings.Number("smtp_port", 465),
		security: strings.ToLower(settings.Text("smtp_security", "ssl")),
		user:     settings.Text("smtp_user", ""),
		password: settings.Text("smtp_password", ""),
		from:     settings.Text("smtp_from", ""),
	}
	if mailer.from == "" {
		mailer.from = mailer.user
	}
	return mailer
}

func (mailer *Mailer) Send(recipient, subject, body string) error {
	if mailer.host == "" {
		return errors.New("smtp_host is not set in walker-server.cfg")
	}
	sender, err := mail.ParseAddress(mailer.from)
	if err != nil {
		return fmt.Errorf("smtp_from / smtp_user %q: %v", mailer.from, err)
	}
	target, err := mail.ParseAddress(recipient)
	if err != nil {
		return fmt.Errorf("address %q: %v", recipient, err)
	}
	client, err := mailer.connect()
	if err != nil {
		return err
	}
	defer client.Close()
	if mailer.user != "" {
		if err := client.Auth(smtp.PlainAuth("", mailer.user, mailer.password, mailer.host)); err != nil {
			return fmt.Errorf("login to %s as %s: %v", mailer.host, mailer.user, err)
		}
	}
	if err := client.Mail(sender.Address); err != nil {
		return fmt.Errorf("sender %s: %v", sender.Address, err)
	}
	if err := client.Rcpt(target.Address); err != nil {
		return fmt.Errorf("recipient %s: %v", target.Address, err)
	}
	writer, err := client.Data()
	if err != nil {
		return err
	}
	if _, err := writer.Write(composeLetter(sender, target, subject, body)); err != nil {
		return err
	}
	if err := writer.Close(); err != nil {
		return err
	}
	return client.Quit()
}

func (mailer *Mailer) connect() (*smtp.Client, error) {
	address := net.JoinHostPort(mailer.host, fmt.Sprint(mailer.port))
	tlsConfig := &tls.Config{ServerName: mailer.host}
	dialer := &net.Dialer{Timeout: 20 * time.Second}
	switch mailer.security {
	case "ssl":
		connection, err := tls.DialWithDialer(dialer, "tcp", address, tlsConfig)
		if err != nil {
			return nil, fmt.Errorf("connect %s (ssl): %v", address, err)
		}
		return smtp.NewClient(connection, mailer.host)
	case "starttls", "none":
		connection, err := dialer.Dial("tcp", address)
		if err != nil {
			return nil, fmt.Errorf("connect %s: %v", address, err)
		}
		client, err := smtp.NewClient(connection, mailer.host)
		if err != nil {
			return nil, err
		}
		if mailer.security == "starttls" {
			if err := client.StartTLS(tlsConfig); err != nil {
				client.Close()
				return nil, fmt.Errorf("starttls %s: %v", address, err)
			}
		}
		return client, nil
	}
	return nil, fmt.Errorf("smtp_security %q: ssl, starttls or none", mailer.security)
}

// composeLetter: headers and a base64 UTF-8 text body, lines of 76 characters
func composeLetter(sender, target *mail.Address, subject, body string) []byte {
	var letter strings.Builder
	letter.WriteString("From: " + sender.String() + "\r\n")
	letter.WriteString("To: " + target.String() + "\r\n")
	letter.WriteString("Subject: " + mime.BEncoding.Encode("utf-8", subject) + "\r\n")
	letter.WriteString("Date: " + time.Now().Format(time.RFC1123Z) + "\r\n")
	letter.WriteString(fmt.Sprintf("Message-ID: <%d.walker@%s>\r\n", time.Now().UnixNano(), domainOf(sender.Address)))
	letter.WriteString("MIME-Version: 1.0\r\n")
	letter.WriteString("Content-Type: text/plain; charset=utf-8\r\n")
	letter.WriteString("Content-Transfer-Encoding: base64\r\n\r\n")
	encoded := base64.StdEncoding.EncodeToString([]byte(body))
	for len(encoded) > 76 {
		letter.WriteString(encoded[:76] + "\r\n")
		encoded = encoded[76:]
	}
	letter.WriteString(encoded + "\r\n")
	return []byte(letter.String())
}

func domainOf(address string) string {
	if at := strings.LastIndex(address, "@"); at >= 0 {
		return address[at+1:]
	}
	return "localhost"
}
