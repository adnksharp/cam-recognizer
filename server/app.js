import express from 'express'

const app = express()
const host = 'localhost'
const port = 3000

const CAMERA_UNKNOWN = -1

let CAMERA = {
	id: -1,
	status: CAMERA_UNKNOWN,
	name: 'Unknown',
	image: null,
	gray: null,
	hsv: null,
	process: null
}

let COLOR_RULES = {}

let META = {
	timestamp: null,
	total: 0,
	counts: {},
	elements: []
}

app.use(express.json())
app.use((req, res, next) => {
	res.setHeader('Access-Control-Allow-Origin', '*')
	res.setHeader('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS')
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

const rawJpegParser = express.raw({ type: 'image/jpeg', limit: '10mb' })

for (const channel of ['image', 'gray', 'hsv', 'process']) {
	app.get(`/camera/${channel}`, (req, res) => {
		const buffer = CAMERA[channel]
		if (!buffer) {
			res.sendStatus(204)
			return
		}
		res.setHeader('Content-Type', 'image/jpeg')
		res.status(200).send(buffer)
	})

	app.post(`/camera/${channel}`, rawJpegParser, (req, res) => {
		CAMERA[channel] = Buffer.isBuffer(req.body) && req.body.length > 0 ? req.body : null
		res.sendStatus(200)
	})
}

app.get('/recognizer/colors', (req, res) => {
	res.status(200).json(COLOR_RULES)
})

app.post('/recognizer/colors', (req, res) => {
	const { key, name, min, max } = req.body
	if (!key || !Array.isArray(min) || !Array.isArray(max)) {
		res.status(400).json({ error: 'Formato inválido' })
		return
	}
	COLOR_RULES[key] = {
		name: name || key,
		min: min.map(Number),
		max: max.map(Number)
	}
	res.status(200).json({ message: 'Regla actualizada', colors: COLOR_RULES })
})

app.delete('/recognizer/colors/:key', (req, res) => {
	const { key } = req.params
	if (Object.prototype.hasOwnProperty.call(COLOR_RULES, key)) {
		delete COLOR_RULES[key]
	}
	res.status(200).json({ message: 'Regla eliminada', colors: COLOR_RULES })
})

app.get('/meta', (req, res) => {
	res.status(200).json(META)
})

app.post('/meta', (req, res) => {
	META = req.body
	res.sendStatus(200)
})

app.listen(port, () => {
	console.log(`> http://${host}:${port}/`)
})
