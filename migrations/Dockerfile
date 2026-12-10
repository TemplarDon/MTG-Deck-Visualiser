# One-shot migration runner: goose over every SQL file in this folder, as the postgres superuser.
FROM golang:1.26-alpine AS build
RUN go install github.com/pressly/goose/v3/cmd/goose@v3.30.2
FROM alpine:3.22
COPY --from=build /go/bin/goose /usr/local/bin/goose
COPY *.sql /migrations/
ENTRYPOINT ["goose", "-dir", "/migrations", "postgres"]
CMD ["up"]
