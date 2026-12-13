# deck-import-service: deck link importer. Built from the repo root so libs/ is in reach.
FROM golang:1.26-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY libs ./libs
COPY services/deck-import-service ./services/deck-import-service
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/service ./services/deck-import-service

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/service /service
USER nonroot
ENTRYPOINT ["/service"]
