# hub-api-server: public REST API. Built from the repo root so libs/ is in reach.
FROM golang:1.26-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY libs ./libs
COPY services/hub-api-server ./services/hub-api-server
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/service ./services/hub-api-server

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/service /service
USER nonroot
ENTRYPOINT ["/service"]
