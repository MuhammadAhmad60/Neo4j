import json
from pydantic import BaseModel
from fastapi import FastAPI, HTTPException
from typing import Dict
from dotenv import load_dotenv
import logging
import os
from neo4j import GraphDatabase

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Neo4j Connection details
NEO4J_URI = os.getenv("NEO4J_URI", "neo4j://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "Ahmedtahir60#")

app = FastAPI()


def get_driver():
    """Create and return the Neo4j driver instance"""
    try:
        driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        driver.verify_connectivity()
        logger.info("Successfully connected to Neo4j")
        return driver
    except Exception as e:
        logger.error(f"Failed to connect to Neo4j: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to connect to Neo4j: {str(e)}")


def load_data():
    try:
        with open("cars_data.json", "r") as f:
            data = json.load(f)
        logger.info(f"Loaded JSON: {len(data['nodes'])} nodes, {len(data['relationships'])} relationships")
        return data
    except FileNotFoundError:
        logger.error("cars_data.json not found")
        raise HTTPException(status_code=404, detail="cars_data.json not found")
    except json.JSONDecodeError:
        logger.error("Invalid JSON in cars_data.json")
        raise HTTPException(status_code=400, detail="Invalid JSON in cars_data.json")


def create_nodes(session, nodes):
    """Creates Nodes in Neo4j"""
    nodes_created = 0
    for node in nodes:
        labels = ":".join(node["labels"])
        props = node["properties"]
        props_str = ", ".join([f"{k}: ${k}" for k in props])
        query = f"CREATE (n:{labels} {{{props_str}}})"
        session.run(query, **props)
        nodes_created += 1
        logger.debug(f"Created Node {labels}, id: {props['id']}")
    return nodes_created


def create_relationships(session, relationships):
    """Creates relationships in Neo4j"""
    relationships_created = 0
    for rel in relationships:
        query = (
            f"MATCH (start {{id: $start_id}}), (end {{id: $end_id}}) "
            f"CREATE (start)-[:{rel['type']}]->(end)"
        )
        session.run(query, start_id=rel['start'], end_id=rel['end'])
        relationships_created += 1
        logger.debug(f"Created Relationship: {rel['type']}")
    return relationships_created


class CarData(BaseModel):
    id: str
    properties: Dict


@app.get("/test_connection")
def test_connection():
    """Test Neo4j Connection"""
    driver = get_driver()
    try:
        with driver.session(database="neo4j") as session:
            result = session.run("RETURN 'Connection successful!' AS message")
            message = result.single()["message"]
        return {"message": message}
    except Exception as e:
        logger.error(f" Test Connection Failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Test Connection Failed: {str(e)}")
    finally:
        driver.close()


@app.get("/import_data")
def import_data():
    driver = get_driver()
    try:
        with driver.session(database="neo4j") as session:
            # clear database
            session.run("MATCH (n) DETACH DELETE n")
            data = load_data()
            nodes_created = create_nodes(session, data["nodes"])
            relationships_created = create_relationships(session, data["relationships"])
            return {
                "status": "success",
                "nodes_created": nodes_created,
                "relationships_created": relationships_created
            }
    except Exception as e:
        logger.error(f"Import Failed {str(e)}")
        raise HTTPException(status_code=500, detail=f"Import Failed {str(e)}")
    finally:
        driver.close()


@app.post("/add_car")
def add_car(car_data: CarData):
    """Add a new car to Neo4j"""
    driver = get_driver()
    try:
        with driver.session(database="neo4j") as session:
            props = car_data.properties
            props["id"] = car_data.id
            props.setdefault("fuel_type", "Unknown")
            props.setdefault("price", 30000)
            props.setdefault("year", 2020)
            if props["fuel_type"] in ["Electric", "Hybrid"]:
                props.setdefault("battery_range", 400)

            props_str = ", ".join([f"{k}: ${k}" for k in props])
            session.run(f"MERGE (c:Car {{{props_str}}})", **props)
            logger.debug(f"Merged car: {car_data.id}")
            if "manufacturer_id" in props and "engine_id" in props:
                session.run(
                    "MATCH (c:Car {id: $car_id}), (m:Manufacturer {id: $man_id}) "
                    "MERGE (c)-[:MANUFACTURED_BY]->(m)",
                    car_id=car_data.id, man_id=props["manufacturer_id"]
                )
                session.run(
                    "MATCH (c:Car {id: $car_id}), (e:Engine {id: $eng_id}) "
                    "MERGE (c)-[:HAS_ENGINE]->(e)",
                    car_id=car_data.id, eng_id=props["engine_id"]
                )
                logger.debug(f"Created relationships for {car_data.id}")
            # Result: Fetch the created car for confirmation
            result = session.run(
                "MATCH (c:Car {id: $id}) "
                "OPTIONAL MATCH (c)-[:MANUFACTURED_BY]->(m) "
                "OPTIONAL MATCH (c)-[:HAS_ENGINE]->(e) "
                "RETURN c.id AS id, c.fuel_type AS fuel_type, c.price AS price, m.id AS manufacturer, e.id AS engine",
                id=car_data.id
            ).single()
            return {
                "status": "success",
                "added_car": {
                    "id": result["id"],
                    "fuel_type": result["fuel_type"],
                    "price": result["price"],
                    "manufacturer": result["manufacturer"],
                    "engine": result["engine"]
                }
            }
    except Exception as e:
        logger.error(f"Failed to add car: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to add car: {str(e)}")
    finally:
        driver.close()