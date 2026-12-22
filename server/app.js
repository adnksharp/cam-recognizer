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


app.listen(port, () => {
	console.log(`> http://${host}:${port}/`)
})
