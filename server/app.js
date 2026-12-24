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

let OBJECT_TEMPLATES = {}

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

// / list of endpoints

app.get('/', (req, res) => {
	res.status(200).json({
		endpoints: [
			{ method: 'GET', path: '/camera/state' },
			{ method: 'POST', path: '/camera/id' },
			{ method: 'POST', path: '/camera/status' },
			{ method: 'POST', path: '/camera/name' },
			{ method: 'GET', path: '/camera/image' },
			{ method: 'POST', path: '/camera/image' },
			{ method: 'GET', path: '/camera/gray' },
			{ method: 'POST', path: '/camera/gray' },
			{ method: 'GET', path: '/camera/hsv' },
			{ method: 'POST', path: '/camera/hsv' },
			{ method: 'GET', path: '/camera/process' },
			{ method: 'POST', path: '/camera/process' },
			{ method: 'GET', path: '/recognizer/colors' },
			{ method: 'POST', path: '/recognizer/colors' },
			{ method: 'DELETE', path: '/recognizer/colors/:key' },
			{ method: 'GET', path: '/recognizer/objects' },
			{ method: 'POST', path: '/recognizer/objects/:name' },
			{ method: 'GET', path: '/recognizer/objects/:name/image' },
			{ method: 'DELETE', path: '/recognizer/objects/:name' },
			{ method: 'GET', path: '/meta' },
			{ method: 'POST', path: '/meta' }
		]
	})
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

let OBJECT_RULES = {}

app.get('/recognizer/objects', (req, res) => {
	const summary = {}
	for (const [key, entry] of Object.entries(OBJECT_RULES)) {
		summary[key] = { name: entry.name, filename: entry.filename }
	}
	res.status(200).json(summary)
})

app.post(
	'/recognizer/objects/:key',
	express.raw({ type: 'application/octet-stream', limit: '10mb' }),
	(req, res) => {
		const { key } = req.params
		if (!Buffer.isBuffer(req.body) || req.body.length === 0) {
			res.status(400).json({ error: 'Imagen vacía' })
			return
		}
		OBJECT_RULES[key] = {
			name: req.query.name || key,
			filename: req.query.filename || `${key}.png`,
			image: req.body
		}
		res.status(200).json({ message: `Objeto ${key} registrado` })
	}
)

app.get('/recognizer/objects/:key/image', (req, res) => {
	const entry = OBJECT_RULES[req.params.key]
	if (!entry || !entry.image) {
		res.sendStatus(204)
		return
	}
	res.setHeader('Content-Type', 'application/octet-stream')
	res.status(200).send(entry.image)
})

app.delete('/recognizer/objects/:key', (req, res) => {
	delete OBJECT_RULES[req.params.key]
	res.status(200).json({ message: `Objeto ${req.params.key} eliminado` })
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
