import express from 'express'

const app = express()
const host = 'localhost'
const port = 3000

const CAMERA_UNKNOWN = -1

let CAMERA = {
	id: -1,
	status: CAMERA_UNKNOWN,
	name: 'Unknown',
	image: null
}

app.use(express.json())
app.use(express.urlencoded({ extended: true }))
app.use((req, res, next) => {
	res.setHeader('Access-Control-Allow-Origin', '*')
	res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
	res.setHeader('Access-Control-Allow-Headers', 'Content-Type')
	next()
})

app.get('/camera/state', (req, res) => {
	res.status(200).json({ id: CAMERA.id, status: CAMERA.status, name: CAMERA.name })
})

app.post('/camera/id', (req, res) => {
	CAMERA.id = req.body.id
	res.sendStatus(200)
})

app.post('/camera/status', (req, res) => {
	CAMERA.status = req.body.status
	res.sendStatus(200)
})

app.post('/camera/name', (req, res) => {
	CAMERA.name = req.body.name
	res.sendStatus(200)
})

app.get('/camera/image', (req, res) => {
	if (!CAMERA.image) {
		res.sendStatus(204)
		return
	}
	res.setHeader('Content-Type', 'image/jpeg')
	res.status(200).send(CAMERA.image)
})

app.post('/camera/image', express.raw({ type: 'image/jpeg', limit: '50mb' }), (req, res) => {
	CAMERA.image = Buffer.isBuffer(req.body) && req.body.length > 0 ? req.body : null
	res.sendStatus(200)
})

app.listen(port, () => {
	console.log(`> http://${host}:${port}/`)
})
